from django.shortcuts import render
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Case, When, IntegerField, F
from boards.serializers import BoardSerializer, TaskSerializer, AssignedTaskSerializer, UserBoardSerializer, ColumnSerializer, CreateUserSerializer, BoardDetailSerializer, CommentSerializer, TaskDetailSerializer, MyTaskSerializer
from rest_framework import viewsets, generics
from rest_framework.response import Response
from rest_framework.views import APIView
from . models import Board, Task, Column, UserBoard, AssignedTask, Comment
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.exceptions import PermissionDenied, ValidationError
from .permissions import BoardMemberPermission, ColumnPermission, TaskPermission, CommentPermission, AssignmentPermission, MembershipPermission, is_member, is_owner, ROLE_OWNER, ROLE_MEMBER
from rest_framework.decorators import action
from rest_framework import status
from rest_framework.throttling import UserRateThrottle
from .ai import draft_ticket

DRAFT_INPUT_MAX_LENGTH = 500


class DraftRateThrottle(UserRateThrottle):
    scope = "ai_draft"  # rate set in settings


class UserBoardViewSet(viewsets.ModelViewSet):
    serializer_class = UserBoardSerializer
    queryset = UserBoard.objects.all()
    permission_classes = [MembershipPermission]
    http_method_names = ["get", "post", "delete", "head", "options"] # roles can't be edited through the api

    def get_queryset(self):
        qs = UserBoard.objects.filter(board__userboard__user=self.request.user) # only memberships of boards you're in
        board_id = self.request.query_params.get("board")
        if board_id is not None:
            qs = qs.filter(board_id=board_id)
        return qs

    def perform_create(self, serializer):
        board = serializer.validated_data["board"]
        if not is_owner(self.request.user, board):
            raise PermissionDenied("Only the board owner can add members.")
        serializer.save(role=ROLE_MEMBER)

    def perform_destroy(self, instance):
        if instance.role == ROLE_OWNER:
            raise PermissionDenied("The owner can't leave or be removed from the board.")
        with transaction.atomic(): # a former member keeps no assignments on this board
            AssignedTask.objects.filter(user=instance.user, task__board=instance.board).delete()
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

        serializer.save()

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

class CreateUserView(generics.CreateAPIView): # register view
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
        serializer.save(user=self.request.user)