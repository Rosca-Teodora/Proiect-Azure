# lifesaver: https://www.django-rest-framework.org/api-guide/serializers/#modelserializer
from django.conf import settings
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from .models import Board, UserBoard, Column, Task, AssignedTask, Comment, Notification, BoardInvitation, TaskAttachment
from .attachments import check_upload
from .permissions import is_member
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password


def keep_board_unchanged(instance, attrs):
    # an existing task/column can't be moved to another board
    if instance is not None and "board" in attrs and attrs["board"] != instance.board:
        raise serializers.ValidationError({"board": "Cannot move this to another board."})

class AssignedTaskSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = AssignedTask
        fields = ["id", "task", "user", "username"]
        read_only_fields = ["id"]


class TaskSerializer(serializers.ModelSerializer):
    key = serializers.SerializerMethodField()
    assignees = AssignedTaskSerializer(many=True, read_only=True, source="assignments")

    class Meta:
        model = Task
        fields = '__all__'
        read_only_fields = ["id", "number", "created_date", "last_edited_date"]
        validators = []

    def get_key(self, obj):
        return f"{obj.board.key}-{obj.number}"

    def validate(self, attrs):
        keep_board_unchanged(self.instance, attrs)
        board = attrs.get("board", getattr(self.instance, "board", None))
        status = attrs.get("status")
        if status is not None and status.board != board:
            raise serializers.ValidationError({"status": "Column belongs to another board."})
        main_task = attrs.get("main_task")
        if main_task is not None and main_task.board != board:
            raise serializers.ValidationError({"main_task": "Task belongs to another board."})
        return attrs


class ColumnSerializer(serializers.ModelSerializer):
    tasks = TaskSerializer(many=True, read_only=True, source="task_set")
    
    class Meta: 
        model = Column
        fields = '__all__'
        read_only_fields = ["id"]

    def validate(self, attrs):
        keep_board_unchanged(self.instance, attrs)
        return attrs


class UserBoardSerializer(serializers.ModelSerializer):
    # read-only: members join through invitations
    member = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = UserBoard
        fields = ["id", "board", "user", "member", "role"]
        read_only_fields = fields


class BoardInvitationSerializer(serializers.ModelSerializer):
    # the owner invites someone by their exact username (no partial search, so users can't be enumerated)
    username = serializers.CharField(write_only=True)
    invited_username = serializers.CharField(source="invited_user.username", read_only=True)
    invited_by_username = serializers.SerializerMethodField()
    board_name = serializers.CharField(source="board.name", read_only=True)

    class Meta:
        model = BoardInvitation
        fields = ["id", "board", "board_name", "username", "invited_username", "invited_by_username", "status", "created_date", "answered_date"]
        read_only_fields = ["id", "status", "created_date", "answered_date"]

    def get_invited_by_username(self, obj):
        return obj.invited_by.username if obj.invited_by else None

    def validate(self, attrs):
        try:
            attrs["invited_user"] = get_user_model().objects.get(username=attrs.pop("username"))
        except get_user_model().DoesNotExist:
            raise serializers.ValidationError({"username": "No user with that username."})
        board, user = attrs["board"], attrs["invited_user"]
        if UserBoard.objects.filter(board=board, user=user).exists():
            raise serializers.ValidationError({"username": "That user is already a member of this board."})
        if BoardInvitation.objects.filter(board=board, invited_user=user, status=BoardInvitation.Status.PENDING).exists():
            raise serializers.ValidationError({"username": "That user already has a pending invitation to this board."})
        return attrs

class BoardMemberSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(read_only=True, source="user.id")
    username = serializers.CharField(read_only=True, source="user.username")
    membership_id = serializers.IntegerField(read_only=True, source="pk") # needed to remove a member / leave the board

    class Meta:
        model = UserBoard
        fields = ["id", "membership_id", "username", "role"]

class BoardSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField() # the current user's role on this board

    class Meta:
        model = Board 
        fields = '__all__'

    def get_role(self, obj):
        request = self.context.get("request")
        if request is None:
            return None
        membership = UserBoard.objects.filter(board=obj, user=request.user).first()
        return membership.role if membership else None

class BoardDetailSerializer(serializers.ModelSerializer):
    members = BoardMemberSerializer(many=True, read_only=True, source="userboard_set")
    columns = ColumnSerializer(many=True, read_only=True, source="column_set")
    
    class Meta:
        model = Board
        fields = ["id", "name", "key", "created_date", "members", "columns"]

class CreateUserSerializer(serializers.ModelSerializer):
    class Meta: 
        model = get_user_model()
        fields = ['username', 'password']
        extra_kwargs = {'password': {'write_only': True}}

    def validate(self, attrs):
        validate_password(attrs["password"], user=get_user_model()(username=attrs["username"]))
        return attrs

    def create(self, valid_data):
        user = get_user_model()(username = valid_data['username'])
        user.set_password(valid_data['password'])
        user.save()
        return user

class CommentSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = Comment
        fields = ["id", "task", "text", "author", "created_date", "last_edited_date"]
        read_only_fields = ["id", "created_date", "last_edited_date"]

    def update(self, instance, validated_data):
        validated_data.pop("task", None)
        return super().update(instance, validated_data)


class TaskAttachmentSerializer(serializers.ModelSerializer):
    # the stored path never leaves the api: files are only served through /download/
    file = serializers.FileField(write_only=True)
    name = serializers.CharField(source="original_name", read_only=True)
    uploaded_by_username = serializers.SerializerMethodField()

    class Meta:
        model = TaskAttachment
        fields = ["id", "task", "file", "name", "content_type", "size", "uploaded_by", "uploaded_by_username", "created_date"]
        read_only_fields = ["id", "content_type", "size", "uploaded_by", "created_date"]

    def get_uploaded_by_username(self, obj):
        return obj.uploaded_by.username if obj.uploaded_by else None

    def validate_task(self, task):
        # checked before the file, so non-members get 403 without learning anything about their upload
        if not is_member(self.context["request"].user, task.board):
            raise PermissionDenied("You are not a member of this board.")
        return task

    def validate(self, attrs):
        upload = attrs["file"]
        name, content_type = check_upload(upload)
        if attrs["task"].attachments.count() >= settings.ATTACHMENT_MAX_PER_TASK:
            raise serializers.ValidationError({"file": f"A task can have at most {settings.ATTACHMENT_MAX_PER_TASK} attachments."})
        upload.name = name # attachment_path only takes the extension from it
        attrs.update(original_name=name, content_type=content_type, size=upload.size)
        return attrs


class MyTaskSerializer(serializers.ModelSerializer):
    # flat task row for the home page, with enough board/column info to link to it
    key = serializers.SerializerMethodField()
    board_key = serializers.CharField(source="board.key", read_only=True)
    board_name = serializers.CharField(source="board.name", read_only=True)
    status_name = serializers.CharField(source="status.name", read_only=True)

    class Meta:
        model = Task
        fields = ["id", "key", "title", "priority", "deadline", "board", "board_key", "board_name", "status", "status_name"]
        read_only_fields = fields

    def get_key(self, obj):
        return f"{obj.board.key}-{obj.number}"


class TaskDetailSerializer(serializers.ModelSerializer):
    key = serializers.SerializerMethodField()
    comments = CommentSerializer(many=True, read_only=True, source="comment_set")
    assignees = AssignedTaskSerializer(many=True, read_only=True, source="assignments")
    attachments = TaskAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = Task
        fields = ["id", "key", "title", "description", "created_date",
                  "last_edited_date", "deadline", "number", "position",
                  "priority", "board", "status", "comments", "assignees", "attachments"]
        read_only_fields = ["id", "number", "created_date", "last_edited_date"]
        validators = []
    
    def get_key(self, obj):
        return f"{obj.board.key}-{obj.number}"


class NotificationSerializer(serializers.ModelSerializer):
    # message and link are built from the related objects, so they follow renames
    actor_username = serializers.SerializerMethodField()
    message = serializers.SerializerMethodField()
    detail = serializers.SerializerMethodField()
    link = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = ["id", "kind", "read", "created_date", "actor_username", "board", "task", "comment",
                  "invitation", "invitation_status", "message", "detail", "link"]
        read_only_fields = fields

    invitation_status = serializers.CharField(source="invitation.status", read_only=True, default=None)

    def get_actor_username(self, obj):
        return obj.actor.username if obj.actor else None

    def get_message(self, obj):
        actor = obj.actor.username if obj.actor else "Someone"
        if obj.kind == Notification.Kind.ADDED_TO_BOARD:
            return f"{actor} added you to {obj.board.name}"
        if obj.kind == Notification.Kind.BOARD_INVITE:
            return f"{actor} wants to add you to {obj.board.name}"
        if obj.kind == Notification.Kind.INVITE_ACCEPTED:
            return f"{actor} joined {obj.board.name}"
        key = f"{obj.board.key}-{obj.task.number}"
        if obj.kind == Notification.Kind.ASSIGNED:
            return f"{actor} assigned you to {key}"
        if obj.kind == Notification.Kind.ATTACHMENT:
            return f"{actor} attached a file to {key}"
        return f"{actor} commented on {key}"

    def get_detail(self, obj):
        # second line: what the comment says, or which task it is
        if obj.comment is not None:
            text = obj.comment.text
            return text if len(text) <= 90 else text[:89].rstrip() + "…"
        if obj.task is not None:
            return obj.task.title
        return None

    def get_link(self, obj):
        # frontend route of the thing the notification is about
        if obj.kind == Notification.Kind.BOARD_INVITE:
            return None # answered with accept/decline; the board isn't visible before accepting
        if obj.task_id is None:
            return f"/boards/{obj.board_id}"
        link = f"/boards/{obj.board_id}/tasks/{obj.task_id}"
        if obj.comment_id is not None:
            link += f"#comment-{obj.comment_id}"
        return link
