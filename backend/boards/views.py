from django.shortcuts import render
from django.conf import settings
from django.http import Http404, FileResponse
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView, TokenVerifyView
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Case, When, IntegerField, F, Q
from django.utils import timezone
from boards.serializers import BoardSerializer, TaskSerializer, AssignedTaskSerializer, UserBoardSerializer, ColumnSerializer, CreateUserSerializer, BoardDetailSerializer, CommentSerializer, TaskDetailSerializer, MyTaskSerializer, NotificationSerializer, BoardInvitationSerializer, TaskAttachmentSerializer
from rest_framework import viewsets, generics, mixins
from rest_framework.response import Response
from rest_framework.views import APIView
from . models import Board, Task, Column, UserBoard, AssignedTask, Comment, Notification, BoardInvitation, TaskAttachment
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.exceptions import PermissionDenied, ValidationError
from .permissions import BoardMemberPermission, ColumnPermission, TaskPermission, CommentPermission, AssignmentPermission, MembershipPermission, AttachmentPermission, is_member, is_owner, ROLE_OWNER, ROLE_MEMBER
from rest_framework.decorators import action
from rest_framework import status
from rest_framework.throttling import UserRateThrottle
from .ai import draft_ticket
from .notifications import notify

DRAFT_INPUT_MAX_LENGTH = 500


class DraftRateThrottle(UserRateThrottle):
    scope = "ai_draft"  # rate set in settings


class AttachmentUploadThrottle(UserRateThrottle):
    scope = "attachment_upload"  # rate set in settings


class UserBoardViewSet(viewsets.ModelViewSet):
    serializer_class = UserBoardSerializer
    queryset = UserBoard.objects.all()
    permission_classes = [MembershipPermission]
    http_method_names = ["get", "delete", "head", "options"] # no create (members join through invitations), no role edits

    def get_queryset(self):
        qs = UserBoard.objects.filter(board__userboard__user=self.request.user) # only memberships of boards you're in
        board_id = self.request.query_params.get("board")
        if board_id is not None:
            qs = qs.filter(board_id=board_id)
        return qs

    def perform_destroy(self, instance):
        if instance.role == ROLE_OWNER:
            raise PermissionDenied("The owner can't leave or be removed from the board.")
        with transaction.atomic(): # a former member keeps no assignments or notifications on this board
            AssignedTask.objects.filter(user=instance.user, task__board=instance.board).delete()
            Notification.objects.filter(recipient=instance.user, board=instance.board).delete()
            instance.delete()

class AssignedTaskViewSet(viewsets.ModelViewSet):
    serializer_class = AssignedTaskSerializer
    queryset = AssignedTask.objects.all()
    permission_classes = [AssignmentPermission]
    http_method_names = ["get", "post", "delete", "head", "options"] # no update: it would skip the checks in perform_create

    def get_queryset(self):
        qs = AssignedTask.objects.filter(
            task__board__userboard__user=self.request.user
        )
        task_id = self.request.query_params.get("task")
        if task_id is not None:
            qs = qs.filter(task_id=task_id)
        return qs

    def perform_create(self, serializer):
        task = serializer.validated_data["task"]
        target_user = serializer.validated_data["user"]
        requester = self.request.user

        # requester's membership row on this board (none if not a member)
        requester_membership = UserBoard.objects.filter(
            board=task.board, user=requester
        ).first()
        if requester_membership is None:
            raise PermissionDenied("You are not a member of this board.")
        # only owner can asign others. anyone can asign themselves
        if target_user != requester and requester_membership.role != "owner":
            raise PermissionDenied("Only the board owner can assign other members.")

        target_is_member = UserBoard.objects.filter(
            board=task.board, user=target_user
        ).exists()
        if not target_is_member:
            raise PermissionDenied("That user is not a member of this board.")

        with transaction.atomic(): # the assignment and its notification are saved together or not at all
            serializer.save()
            notify(Notification.Kind.ASSIGNED, requester, task.board, [target_user], task=task) # self-assigning notifies no one

class BoardViewSet(viewsets.ModelViewSet):
    serializer_class = BoardSerializer
    queryset = Board.objects.all()
    permission_classes = [IsAuthenticated, BoardMemberPermission] # setting permission_classes replaces the default, so keep IsAuthenticated

    def get_queryset(self):
        return Board.objects.filter(userboard__user = self.request.user) # double underscore lookup "__" de la Board la UserBoard la user
    
    def perform_create(self, serializer):
        board = serializer.save()
        UserBoard.objects.create(board = board, user = self.request.user, role=ROLE_OWNER)

    def get_serializer_class(self): # return diff serializer based on actual request. if details are needed return the columns as well (seperate Detailed serializer) else return flat one
        if self.action == "retrieve":
            return BoardDetailSerializer
        return BoardSerializer
    

class ColumnViewSet(viewsets.ModelViewSet):
    serializer_class = ColumnSerializer
    queryset = Column.objects.all()
    permission_classes = [IsAuthenticated, ColumnPermission]
    
    def get_queryset(self):
        return Column.objects.filter(board__userboard__user = self.request.user) # column -> board -> userboard -> user = current request's user

    def perform_create(self, serializer): # object permissions don't run on POST
        if not is_owner(self.request.user, serializer.validated_data["board"]):
            raise PermissionDenied("Only the board owner can add columns.")
        serializer.save()

    def perform_destroy(self, instance):
        # tasks protect their column (on_delete=PROTECT), answer with 400 instead of a server error
        if instance.task_set.exists():
            raise ValidationError({"detail": "Move or delete the tasks in this column first."})
        instance.delete()

class TaskViewSet(viewsets.ModelViewSet):
    serializer_class = TaskSerializer
    queryset = Task.objects.all()
    permission_classes = [IsAuthenticated, TaskPermission]
    
    def get_queryset(self):
        return Task.objects.filter(board__userboard__user = self.request.user) 

    def perform_create(self, serializer): # object permissions don't run on POST
        if not is_member(self.request.user, serializer.validated_data["board"]):
            raise PermissionDenied("You are not a member of this board.")
        serializer.save()

    def get_serializer_class(self): # return diff serializer based on actual request. if details are needed return the columns as well (seperate Detailed serializer) else return flat one
        if self.action == "retrieve":
            return TaskDetailSerializer
        return TaskSerializer

    @action(detail=False, methods=["get"], url_path="assigned-to-me", permission_classes=[IsAuthenticated])
    def assigned_to_me(self, request):
        # tasks assigned to me, only from boards i'm still a member of
        priority_rank = Case(
            When(priority=Task.Priority.HIGH, then=0),
            When(priority=Task.Priority.MED, then=1),
            default=2,
            output_field=IntegerField(),
        )
        tasks = (
            Task.objects.filter(assignments__user=request.user, board__userboard__user=request.user)
            .select_related("board", "status")
            .order_by(F("deadline").asc(nulls_last=True), priority_rank, "board__key", "number")
        )
        return Response(MyTaskSerializer(tasks, many=True).data)

    @action(detail=False, methods=["post"], throttle_classes=[DraftRateThrottle])
    def draft(self, request):
        user_input = str(request.data.get("input", "")).strip()
        if not user_input:
            return Response(
                {"error": "No input provided"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(user_input) > DRAFT_INPUT_MAX_LENGTH:
            return Response(
                {"error": f"Input is too long (max {DRAFT_INPUT_MAX_LENGTH} characters)"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            result = draft_ticket(user_input)
        except RuntimeError:
            return Response(
                {"error": "AI service unavailable"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except ValueError:
            return Response(
                {"error": "Could not draft a ticket from that input"},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return Response(result)

class PasswordLoginOnly:
    # the password endpoints disappear (404) when PASSWORD_LOGIN_ENABLED is false
    def initial(self, request, *args, **kwargs):
        if not settings.PASSWORD_LOGIN_ENABLED:
            raise Http404
        super().initial(request, *args, **kwargs)


class PasswordTokenObtainPairView(PasswordLoginOnly, TokenObtainPairView):
    pass


class PasswordTokenRefreshView(PasswordLoginOnly, TokenRefreshView):
    pass


class PasswordTokenVerifyView(PasswordLoginOnly, TokenVerifyView):
    pass


class CreateUserView(PasswordLoginOnly, generics.CreateAPIView): # register view
    serializer_class = CreateUserSerializer
    queryset = get_user_model().objects.all()
    permission_classes = [AllowAny]

class MeView(APIView):
    def get(self, request):
        return Response({"id": request.user.id, "username": request.user.username})

class CommentViewSet(viewsets.ModelViewSet):
    serializer_class = CommentSerializer
    queryset = Comment.objects.all()
    permission_classes = [CommentPermission]

    def get_queryset(self):
        qs = Comment.objects.filter(task__board__userboard__user=self.request.user)
        task_id = self.request.query_params.get("task")
        if task_id is not None:
            qs = qs.filter(task_id=task_id)
        return qs

    def perform_create(self, serializer):
        task = serializer.validated_data["task"]
        is_member = UserBoard.objects.filter(
            board=task.board, user=self.request.user
        ).exists()
        if not is_member:
            raise PermissionDenied("You are not a member of this board")
        with transaction.atomic(): # the comment and its notifications are saved together or not at all
            comment = serializer.save(user=self.request.user)
            assignees = [a.user for a in task.assignments.select_related("user")]
            notify(Notification.Kind.COMMENT, self.request.user, task.board, assignees, task=task, comment=comment)


class NotificationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    # read-only for users: notifications are only created through notify()
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Notification.objects.filter(recipient=self.request.user).select_related("actor", "board", "task", "comment")

    def list(self, request):
        latest = self.get_queryset()[:50]
        return Response(self.get_serializer(latest, many=True).data)

    @action(detail=False, methods=["get"], url_path="unread-count")
    def unread_count(self, request):
        return Response({"count": self.get_queryset().filter(read=False).count()})

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        notification = self.get_object() # 404 for someone else's notification
        if not notification.read:
            notification.read = True
            notification.save(update_fields=["read"])
        return Response(self.get_serializer(notification).data)

    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        updated = self.get_queryset().filter(read=False).update(read=True)
        return Response({"updated": updated})


class BoardInvitationViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    # owner invites -> invited user accepts (membership created) or declines; owner can cancel while pending
    serializer_class = BoardInvitationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        owned_boards = UserBoard.objects.filter(user=user, role=ROLE_OWNER).values("board")
        qs = (
            BoardInvitation.objects.filter(Q(invited_user=user) | Q(board__in=owned_boards)) # received, or sent on my boards
            .select_related("board", "invited_user", "invited_by")
        )
        board_id = self.request.query_params.get("board")
        if board_id is not None:
            qs = qs.filter(board_id=board_id)
        status_filter = self.request.query_params.get("status")
        if status_filter is not None:
            qs = qs.filter(status=status_filter.upper())
        return qs

    def perform_create(self, serializer):
        board = serializer.validated_data["board"]
        if not is_owner(self.request.user, board):
            raise PermissionDenied("Only the board owner can invite members.")
        with transaction.atomic():
            invitation = serializer.save(invited_by=self.request.user)
            notify(Notification.Kind.BOARD_INVITE, self.request.user, board, [invitation.invited_user], invitation=invitation)

    def _close(self, request, pk, new_status, allowed):
        # moves a pending invitation to its final status; locked so two answers can't both win
        with transaction.atomic():
            invitation = BoardInvitation.objects.select_for_update().get(pk=self.get_object().pk)
            if not allowed(invitation):
                raise PermissionDenied("You can't do that with this invitation.")
            if invitation.status != BoardInvitation.Status.PENDING:
                raise ValidationError({"detail": "This invitation is no longer pending."})
            invitation.status = new_status
            invitation.answered_date = timezone.now()
            invitation.save(update_fields=["status", "answered_date"])
            return invitation

    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        is_invited = lambda inv: inv.invited_user_id == request.user.id
        with transaction.atomic():
            invitation = self._close(request, pk, BoardInvitation.Status.ACCEPTED, is_invited)
            UserBoard.objects.get_or_create(board=invitation.board, user=request.user, defaults={"role": ROLE_MEMBER})
            Notification.objects.filter(invitation=invitation, recipient=request.user).update(read=True)
            if invitation.invited_by is not None:
                notify(Notification.Kind.INVITE_ACCEPTED, request.user, invitation.board, [invitation.invited_by])
        return Response(self.get_serializer(invitation).data)

    @action(detail=True, methods=["post"])
    def decline(self, request, pk=None):
        is_invited = lambda inv: inv.invited_user_id == request.user.id
        invitation = self._close(request, pk, BoardInvitation.Status.DECLINED, is_invited)
        Notification.objects.filter(invitation=invitation, recipient=request.user).update(read=True)
        return Response(self.get_serializer(invitation).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        owns_board = lambda inv: is_owner(request.user, inv.board)
        with transaction.atomic():
            invitation = self._close(request, pk, BoardInvitation.Status.CANCELLED, owns_board)
            Notification.objects.filter(invitation=invitation, kind=Notification.Kind.BOARD_INVITE).delete() # nothing left to answer
        return Response(self.get_serializer(invitation).data)


class TaskAttachmentViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    # list, upload (multipart), delete and download; no edits: a changed file is a new upload
    serializer_class = TaskAttachmentSerializer
    permission_classes = [IsAuthenticated, AttachmentPermission]

    def get_queryset(self):
        qs = TaskAttachment.objects.filter(task__board__userboard__user=self.request.user).select_related("uploaded_by", "task__board")
        task_id = self.request.query_params.get("task")
        if task_id is not None:
            qs = qs.filter(task_id=task_id)
        return qs

    def get_throttles(self):
        throttles = super().get_throttles()
        if self.action == "create":
            throttles.append(AttachmentUploadThrottle())
        return throttles

    def perform_create(self, serializer):
        task = serializer.validated_data["task"]
        attachment = None
        try:
            with transaction.atomic(): # the attachment and its notifications are saved together or not at all
                attachment = serializer.save(uploaded_by=self.request.user)
                assignees = [a.user for a in task.assignments.select_related("user")]
                notify(Notification.Kind.ATTACHMENT, self.request.user, task.board, assignees, task=task)
        except Exception:
            # the file is written to storage before the row; on rollback remove it so it isn't left orphaned
            if attachment is not None and attachment.file.name:
                attachment.file.storage.delete(attachment.file.name)
            raise

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        attachment = self.get_object() # 404 outside your boards
        try:
            file = attachment.file.open("rb")
        except FileNotFoundError:
            raise Http404
        response = FileResponse(file, as_attachment=True, filename=attachment.original_name, content_type=attachment.content_type)
        response["X-Content-Type-Options"] = "nosniff" # the browser must not guess another type
        response["Cache-Control"] = "private, no-store" # files of private boards stay out of shared caches
        return response
