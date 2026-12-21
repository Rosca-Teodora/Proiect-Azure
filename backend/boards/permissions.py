from rest_framework import permissions
from .models import UserBoard

ROLE_OWNER = "owner"
ROLE_MEMBER = "member"


def is_member(user, board):
    return UserBoard.objects.filter(board=board, user=user).exists()


def is_owner(user, board):
    return UserBoard.objects.filter(board=board, user=user, role=ROLE_OWNER).exists()


class BoardMemberPermission(permissions.BasePermission):
    # members can read the board, only the owner can rename or delete it
    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return is_member(request.user, obj)
        return is_owner(request.user, obj)


class ColumnPermission(permissions.BasePermission):
    # members see the columns, only the owner changes the board's structure
    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return is_member(request.user, obj.board)
        return is_owner(request.user, obj.board)


class TaskPermission(permissions.BasePermission):
    # members create, edit and move tasks, only the owner deletes them
    def has_object_permission(self, request, view, obj):
        if request.method == "DELETE":
            return is_owner(request.user, obj.board)
        return is_member(request.user, obj.board)


class CommentPermission(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True          # read: queryset scoping already gates to members
        if obj.user == request.user:
            return True          # write: the author
        return is_owner(request.user, obj.task.board)


class AssignmentPermission(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True
        # obj is the AssignedTask being deleted
        if obj.user == request.user:
            return True  # unassign yourself
        return is_owner(request.user, obj.task.board)


class MembershipPermission(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True  # queryset scoping already gates to members
        if obj.user == request.user:
            return True  # leave the board yourself
        return is_owner(request.user, obj.board)  # owner removes others


class AttachmentPermission(permissions.BasePermission):
    # members list and download, only the uploader or the owner deletes
    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return is_member(request.user, obj.task.board)
        if obj.uploaded_by_id == request.user.id:
            return True
        return is_owner(request.user, obj.task.board)
