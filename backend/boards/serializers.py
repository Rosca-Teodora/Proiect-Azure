# lifesaver: https://www.django-rest-framework.org/api-guide/serializers/#modelserializer
from rest_framework import serializers
from .models import Board, UserBoard, Column, Task, AssignedTask, Comment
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
    # the owner adds someone by their exact username (no partial search, so users can't be enumerated)
    username = serializers.CharField(write_only=True)
    member = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = UserBoard
        fields = ["id", "board", "user", "username", "member", "role"]
        read_only_fields = ["id", "user", "role"]

    def validate(self, attrs):
        try:
            attrs["user"] = get_user_model().objects.get(username=attrs.pop("username"))
        except get_user_model().DoesNotExist:
            raise serializers.ValidationError({"username": "No user with that username."})
        if UserBoard.objects.filter(board=attrs["board"], user=attrs["user"]).exists():
            raise serializers.ValidationError({"username": "That user is already a member of this board."})
        return attrs

class BoardMemberSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(read_only=True, source="user.id")
    username = serializers.CharField(read_only=True, source="user.username")

    class Meta:
        model = UserBoard
        fields = ["id", "username", "role"]

class BoardSerializer(serializers.ModelSerializer):
    class Meta:
        model = Board 
        fields = '__all__'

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


class TaskDetailSerializer(serializers.ModelSerializer):
    key = serializers.SerializerMethodField()
    comments = CommentSerializer(many=True, read_only=True, source="comment_set")
    assignees = AssignedTaskSerializer(many=True, read_only=True, source="assignments")

    class Meta:
        model = Task
        fields = ["id", "key", "title", "description", "created_date",
                  "last_edited_date", "deadline", "number", "position",
                  "priority", "board", "status", "comments", "assignees"]
        read_only_fields = ["id", "number", "created_date", "last_edited_date"]
        validators = []
    
    def get_key(self, obj):
        return f"{obj.board.key}-{obj.number}"