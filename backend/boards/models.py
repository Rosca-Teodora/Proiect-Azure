import os
import uuid

from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.conf import settings
from django.core.exceptions import ValidationError

class Board(models.Model):
    name = models.CharField(max_length=100)
    created_date = models.DateTimeField(auto_now_add=True)
    key = models.CharField(max_length=5, unique=True)

    def __str__(self):
        return f"{self.key}-{self.name}"

    def save(self, *args, **kwargs):
        self.key = self.key.upper()
        super().save(*args, **kwargs)

class UserBoard(models.Model):
    role = models.CharField(max_length=30)
    
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    board = models.ForeignKey(Board, on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "board"], name="unique_user_per_board")
        ]

    def __str__(self):
        return f"{self.user} on {self.board} ({self.role})"

    
class Column(models.Model): # things like: to do, done, bugs etc.
    name = models.CharField(max_length=50)
    position = models.IntegerField()

    board = models.ForeignKey(Board, on_delete=models.CASCADE) # deleting boards deletes evertything

    def __str__(self):
        return f"{self.name}"

class Task(models.Model):
    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MED = "MED", "Medium"
        HIGH = "HIGH", "High"

    title = models.CharField(max_length=200)
    description = models.CharField(max_length=600, blank=True)
    created_date = models.DateTimeField(auto_now_add=True)
    last_edited_date = models.DateTimeField(auto_now=True)
    deadline = models.DateTimeField(null=True, blank=True)
    number = models.IntegerField(default=1)
    position = models.FloatField()
    priority = models.CharField(max_length=4, choices=Priority.choices, default=Priority.MED)

    board = models.ForeignKey(Board, on_delete=models.CASCADE) # FK needed to not take columns/ statuses from any project, ony from current board
    status = models.ForeignKey(Column, on_delete=models.PROTECT,) # error when deleting column with tasks inside 
    main_task = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="subtasks") # for subtask integration = adjacency list!!!

    def __str__(self):
        return f"{self.board.key}-{self.number}: {self.title}" 

    def clean(self): # keep only one level which is task-> subtask (no task->subtask->subtask->......)
        if self.main_task and self.main_task.main_task:
            raise ValidationError("Cannot give subtasks to another subtask")
        
    def save(self, *args, **kwargs):
        if self._state.adding: # model isnt saved yet
            with transaction.atomic():
                max_number = (
                    Task.objects.select_for_update()
                    .filter(board=self.board) # filter needed bc it should take tasks from a given board not global
                    .aggregate(largest=models.Max("number"))["largest"]
                )
                self.number = (max_number or 0) + 1
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["board", "number"], name="unique_task_number_for_board")
        ]

class AssignedTask(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="assignments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assigned_tasks")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["task", "user"], name="unique_assignee_per_task")
        ]

    def __str__(self):
        return f"{self.user}-{self.task}"

class Comment(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="owner")
    task = models.ForeignKey(Task, on_delete=models.CASCADE)
    text = models.CharField(max_length=600)
    created_date = models.DateTimeField(auto_now_add=True)
    last_edited_date = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_date"]

    def __str__(self):
            return f"{self.text}"


def attachment_path(instance, filename):
    # random name in storage, grouped by board; the original name is only kept in the database
    extension = os.path.splitext(filename)[1].lower()
    return f"attachments/{instance.task.board_id}/{uuid.uuid4().hex}{extension}"


class TaskAttachment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="attachments")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+") # kept if the user is deleted
    file = models.FileField(upload_to=attachment_path, max_length=255) # local disk now, azure blob in january (STORAGES in settings)
    original_name = models.CharField(max_length=255) # cleaned, used for display and as the download name
    content_type = models.CharField(max_length=100) # detected from the contents at upload
    size = models.PositiveIntegerField() # bytes
    created_date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_date", "id"]

    def __str__(self):
        return f"{self.original_name} on {self.task}"


@receiver(post_delete, sender=TaskAttachment)
def delete_attachment_file(sender, instance, **kwargs):
    # runs for direct deletes and for cascades (task or board deleted); the file goes only after the
    # transaction commits, so a rollback doesn't leave a row pointing to a missing file
    name, storage = instance.file.name, instance.file.storage
    if name:
        transaction.on_commit(lambda: storage.delete(name))


class BoardInvitation(models.Model):
    # the owner invites, the membership is only created once the invited user accepts
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACCEPTED = "ACCEPTED", "Accepted"
        DECLINED = "DECLINED", "Declined"
        CANCELLED = "CANCELLED", "Cancelled"

    board = models.ForeignKey(Board, on_delete=models.CASCADE, related_name="invitations")
    invited_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="board_invitations")
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_date = models.DateTimeField(auto_now_add=True)
    answered_date = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_date", "-id"]
        constraints = [ # answered invitations stay as history, but only one can wait for an answer
            models.UniqueConstraint(
                fields=["board", "invited_user"],
                condition=models.Q(status="PENDING"),
                name="one_pending_invitation_per_user_and_board",
            )
        ]

    def __str__(self):
        return f"{self.invited_user} to {self.board} ({self.status})"


class Notification(models.Model):
    # one row per recipient: "actor did <kind> on board/task/comment", read or not
    class Kind(models.TextChoices):
        ASSIGNED = "ASSIGNED", "Assigned to a task"
        COMMENT = "COMMENT", "New comment on an assigned task"
        ADDED_TO_BOARD = "ADDED_TO_BOARD", "Added to a board" # before invitations; kept for old rows
        BOARD_INVITE = "BOARD_INVITE", "Invited to a board"
        INVITE_ACCEPTED = "INVITE_ACCEPTED", "Invitation accepted"
        ATTACHMENT = "ATTACHMENT", "New attachment on an assigned task"

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+") # who did it; kept if the actor is deleted
    kind = models.CharField(max_length=20, choices=Kind.choices)
    board = models.ForeignKey(Board, on_delete=models.CASCADE)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, null=True, blank=True) # none for "added to board"
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, null=True, blank=True) # only for "new comment"
    invitation = models.ForeignKey(BoardInvitation, on_delete=models.CASCADE, null=True, blank=True) # only for invitations
    read = models.BooleanField(default=False)
    created_date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_date", "-id"] # newest first
        indexes = [models.Index(fields=["recipient", "read"])] # the unread count runs on every poll

    def __str__(self):
        return f"{self.get_kind_display()} -> {self.recipient}"


class EntraIdentity(models.Model):
    # links a microsoft account (tenant + object id, both stable) to the local user created at its first sign-in
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="entra_identity")
    tenant_id = models.CharField(max_length=36) # tid claim: the user's directory (personal accounts share one)
    object_id = models.CharField(max_length=36) # oid claim: the user inside that directory
    created_date = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["tenant_id", "object_id"], name="unique_entra_account")
        ]

    def __str__(self):
        return f"{self.user} ({self.tenant_id}/{self.object_id})"
