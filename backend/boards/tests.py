import shutil
import tempfile
import time
from datetime import timedelta
from unittest.mock import patch

import jwt
import requests
from cryptography.hazmat.primitives.asymmetric import rsa

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .authentication import microsoft_keys
from .models import Board, UserBoard, Column, Task, AssignedTask, Notification, BoardInvitation, EntraIdentity, TaskAttachment
from .permissions import ROLE_OWNER, ROLE_MEMBER

User = get_user_model()


class BaseSetup(APITestCase):
    # owner + member on board A, outsider owns board B
    def setUp(self):
        cache.clear()  # throttling counters live in the cache
        self.owner = User.objects.create_user("owner", password="pass-12345")
        self.member = User.objects.create_user("member", password="pass-12345")
        self.outsider = User.objects.create_user("outsider", password="pass-12345")

        self.board = Board.objects.create(name="Alpha", key="ALP")
        UserBoard.objects.create(board=self.board, user=self.owner, role=ROLE_OWNER)
        UserBoard.objects.create(board=self.board, user=self.member, role=ROLE_MEMBER)
        self.column = Column.objects.create(board=self.board, name="To do", position=0)
        self.task = Task.objects.create(board=self.board, status=self.column, title="T", description="", position=0)

        self.other_board = Board.objects.create(name="Beta", key="BET")
        UserBoard.objects.create(board=self.other_board, user=self.outsider, role=ROLE_OWNER)
        self.other_column = Column.objects.create(board=self.other_board, name="To do", position=0)

    def login(self, user):
        self.client.force_authenticate(user)


class MembershipTests(BaseSetup):
    def test_outsider_cannot_see_memberships_of_other_boards(self):
        self.login(self.outsider)
        res = self.client.get("/api/memberships/")
        boards = {m["board"] for m in res.data}
        self.assertNotIn(self.board.id, boards)

    def test_members_cannot_be_added_directly(self):
        # members join only by accepting an invitation
        self.login(self.owner)
        res = self.client.post("/api/memberships/", {"board": self.board.id, "username": "outsider"})
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertFalse(UserBoard.objects.filter(board=self.board, user=self.outsider).exists())

    def test_roles_cannot_be_edited(self):
        self.login(self.member)
        membership = UserBoard.objects.get(board=self.board, user=self.member)
        res = self.client.patch(f"/api/memberships/{membership.id}/", {"role": "owner"})
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_member_can_leave_but_cannot_remove_others(self):
        owner_row = UserBoard.objects.get(board=self.board, user=self.owner)
        member_row = UserBoard.objects.get(board=self.board, user=self.member)
        self.login(self.member)
        self.assertEqual(self.client.delete(f"/api/memberships/{owner_row.id}/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.delete(f"/api/memberships/{member_row.id}/").status_code, status.HTTP_204_NO_CONTENT)

    def test_removed_member_loses_assignments_on_that_board_only(self):
        UserBoard.objects.create(board=self.other_board, user=self.member, role=ROLE_MEMBER)
        other_task = Task.objects.create(board=self.other_board, status=self.other_column, title="O", description="", position=0)
        AssignedTask.objects.create(task=self.task, user=self.member)
        AssignedTask.objects.create(task=other_task, user=self.member)
        self.login(self.owner)
        row = UserBoard.objects.get(board=self.board, user=self.member)
        self.assertEqual(self.client.delete(f"/api/memberships/{row.id}/").status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(AssignedTask.objects.filter(task=self.task, user=self.member).exists())
        self.assertTrue(AssignedTask.objects.filter(task=other_task, user=self.member).exists())

    def test_leaving_removes_own_assignments(self):
        AssignedTask.objects.create(task=self.task, user=self.member)
        self.login(self.member)
        row = UserBoard.objects.get(board=self.board, user=self.member)
        self.client.delete(f"/api/memberships/{row.id}/")
        self.assertFalse(AssignedTask.objects.filter(task=self.task, user=self.member).exists())

    def test_owner_removes_member_but_cannot_leave(self):
        owner_row = UserBoard.objects.get(board=self.board, user=self.owner)
        member_row = UserBoard.objects.get(board=self.board, user=self.member)
        self.login(self.owner)
        self.assertEqual(self.client.delete(f"/api/memberships/{member_row.id}/").status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(self.client.delete(f"/api/memberships/{owner_row.id}/").status_code, status.HTTP_403_FORBIDDEN)


class TaskTests(BaseSetup):
    def test_outsider_cannot_create_task_on_foreign_board(self):
        self.login(self.outsider)
        res = self.client.post("/api/tasks/", {"board": self.board.id, "status": self.column.id, "title": "x", "description": "", "position": 1})
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_task_cannot_use_column_from_another_board(self):
        self.login(self.member)
        res = self.client.post("/api/tasks/", {"board": self.board.id, "status": self.other_column.id, "title": "x", "description": "", "position": 1})
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_task_cannot_be_moved_to_another_board(self):
        self.login(self.member)
        res = self.client.patch(f"/api/tasks/{self.task.id}/", {"board": self.other_board.id})
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        res = self.client.patch(f"/api/tasks/{self.task.id}/", {"status": self.other_column.id})
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_outsider_gets_404_on_foreign_task(self):
        self.login(self.outsider)
        self.assertEqual(self.client.get(f"/api/tasks/{self.task.id}/").status_code, status.HTTP_404_NOT_FOUND)

    def test_member_can_create_and_move_task_within_board(self):
        done = Column.objects.create(board=self.board, name="Done", position=1)
        self.login(self.member)
        res = self.client.post("/api/tasks/", {"board": self.board.id, "status": self.column.id, "title": "x", "description": "", "position": 1})
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        res = self.client.patch(f"/api/tasks/{res.data['id']}/", {"status": done.id})
        self.assertEqual(res.status_code, status.HTTP_200_OK)


class TaskDeleteAndDeadlineTests(BaseSetup):
    def test_member_cannot_delete_task_but_owner_can(self):
        self.login(self.member)
        self.assertEqual(self.client.delete(f"/api/tasks/{self.task.id}/").status_code, status.HTTP_403_FORBIDDEN)
        self.login(self.owner)
        self.assertEqual(self.client.delete(f"/api/tasks/{self.task.id}/").status_code, status.HTTP_204_NO_CONTENT)

    def test_member_can_set_and_clear_deadline(self):
        self.login(self.member)
        deadline = (timezone.now() + timedelta(days=3)).replace(microsecond=0)
        res = self.client.patch(f"/api/tasks/{self.task.id}/", {"deadline": deadline.isoformat()}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.task.refresh_from_db()
        self.assertEqual(self.task.deadline, deadline)
        res = self.client.patch(f"/api/tasks/{self.task.id}/", {"deadline": None}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.task.refresh_from_db()
        self.assertIsNone(self.task.deadline)

    def test_task_can_be_created_with_deadline(self):
        self.login(self.member)
        deadline = (timezone.now() + timedelta(days=1)).replace(microsecond=0)
        res = self.client.post("/api/tasks/", {"board": self.board.id, "status": self.column.id, "title": "D",
                                               "position": 1, "deadline": deadline.isoformat()}, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Task.objects.get(id=res.data["id"]).deadline, deadline)


class ColumnTests(BaseSetup):
    def test_outsider_cannot_create_column_on_foreign_board(self):
        self.login(self.outsider)
        res = self.client.post("/api/columns/", {"board": self.board.id, "name": "Hack", "position": 9})
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_column_cannot_be_moved_to_another_board(self):
        self.login(self.owner)
        res = self.client.patch(f"/api/columns/{self.column.id}/", {"board": self.other_board.id})
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


    def test_member_cannot_add_rename_or_delete_columns(self):
        self.login(self.member)
        empty = Column.objects.create(board=self.board, name="Empty", position=1)
        self.assertEqual(self.client.post("/api/columns/", {"board": self.board.id, "name": "New", "position": 2}).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch(f"/api/columns/{empty.id}/", {"name": "x"}).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.delete(f"/api/columns/{empty.id}/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(f"/api/columns/{empty.id}/").status_code, status.HTTP_200_OK)

    def test_owner_manages_columns(self):
        self.login(self.owner)
        res = self.client.post("/api/columns/", {"board": self.board.id, "name": "Done", "position": 1})
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.client.patch(f"/api/columns/{res.data['id']}/", {"name": "Shipped"}).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.delete(f"/api/columns/{res.data['id']}/").status_code, status.HTTP_204_NO_CONTENT)

    def test_column_with_tasks_cannot_be_deleted(self):
        self.login(self.owner)
        res = self.client.delete(f"/api/columns/{self.column.id}/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(Column.objects.filter(id=self.column.id).exists())


class BoardTests(BaseSetup):
    def test_member_cannot_rename_or_delete_board(self):
        self.login(self.member)
        self.assertEqual(self.client.patch(f"/api/boards/{self.board.id}/", {"name": "x"}).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.delete(f"/api/boards/{self.board.id}/").status_code, status.HTTP_403_FORBIDDEN)

    def test_owner_can_rename_board(self):
        self.login(self.owner)
        self.assertEqual(self.client.patch(f"/api/boards/{self.board.id}/", {"name": "x"}).status_code, status.HTTP_200_OK)

    def test_creator_becomes_owner(self):
        self.login(self.member)
        res = self.client.post("/api/boards/", {"name": "Mine", "key": "MIN"})
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(UserBoard.objects.get(board_id=res.data["id"], user=self.member).role, ROLE_OWNER)


class AssignmentTests(BaseSetup):
    def test_assignment_cannot_be_edited(self):
        assignment = AssignedTask.objects.create(task=self.task, user=self.member)
        self.login(self.member)
        res = self.client.patch(f"/api/assignments/{assignment.id}/", {"user": self.owner.id})
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_member_cannot_assign_others(self):
        self.login(self.member)
        res = self.client.post("/api/assignments/", {"task": self.task.id, "user": self.owner.id})
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_member_can_assign_himself(self):
        self.login(self.member)
        res = self.client.post("/api/assignments/", {"task": self.task.id, "user": self.member.id})
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)


class BoardRoleTests(BaseSetup):
    def test_board_list_shows_my_role(self):
        UserBoard.objects.create(board=self.other_board, user=self.member, role=ROLE_MEMBER)
        self.login(self.member)
        roles = {b["id"]: b["role"] for b in self.client.get("/api/boards/").data}
        self.assertEqual(roles, {self.board.id: ROLE_MEMBER, self.other_board.id: ROLE_MEMBER})
        self.login(self.owner)
        self.assertEqual(self.client.get("/api/boards/").data[0]["role"], ROLE_OWNER)

    def test_board_details_expose_membership_id_for_removal(self):
        self.login(self.owner)
        members = self.client.get(f"/api/boards/{self.board.id}/").data["members"]
        member = next(m for m in members if m["username"] == "member")
        self.assertEqual(member["membership_id"], UserBoard.objects.get(board=self.board, user=self.member).id)
        res = self.client.delete(f"/api/memberships/{member['membership_id']}/")
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(UserBoard.objects.filter(board=self.board, user=self.member).exists())


class AssignedToMeTests(BaseSetup):
    url = "/api/tasks/assigned-to-me/"

    def setUp(self):
        super().setUp()
        self.other_task = Task.objects.create(board=self.board, status=self.column, title="Other", description="", position=1)
        AssignedTask.objects.create(task=self.task, user=self.member)
        AssignedTask.objects.create(task=self.other_task, user=self.owner)

    def test_requires_authentication(self):
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_only_my_assignments_are_listed(self):
        self.login(self.member)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual([t["id"] for t in res.data], [self.task.id])
        self.assertEqual(res.data[0]["key"], "ALP-1")
        self.assertEqual(res.data[0]["status_name"], "To do")

    def test_tasks_disappear_after_leaving_the_board(self):
        UserBoard.objects.filter(board=self.board, user=self.member).delete()
        self.login(self.member)
        self.assertEqual(self.client.get(self.url).data, [])

    def test_outsider_sees_nothing(self):
        self.login(self.outsider)
        self.assertEqual(self.client.get(self.url).data, [])

    def test_sorted_by_deadline_then_priority(self):
        high = Task.objects.create(board=self.board, status=self.column, title="H", description="", position=2, priority=Task.Priority.HIGH)
        soon = Task.objects.create(board=self.board, status=self.column, title="S", description="", position=3,
                                   priority=Task.Priority.LOW, deadline=timezone.now() + timedelta(days=1))
        for t in (high, soon):
            AssignedTask.objects.create(task=t, user=self.member)
        self.login(self.member)
        ids = [t["id"] for t in self.client.get(self.url).data]
        self.assertEqual(ids, [soon.id, high.id, self.task.id])  # deadline first, then high before medium


class AnonymousAccessTests(BaseSetup):
    def test_anonymous_requests_get_401_not_500(self):
        for url in ("/api/boards/", "/api/columns/", "/api/tasks/", f"/api/boards/{self.board.id}/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, status.HTTP_401_UNAUTHORIZED)


class NotificationTests(BaseSetup):
    url = "/api/notifications/"

    def inbox(self, user):
        return list(Notification.objects.filter(recipient=user).values_list("kind", flat=True))

    def test_assigning_someone_notifies_them_with_a_link_to_the_task(self):
        self.login(self.owner)
        self.client.post("/api/assignments/", {"task": self.task.id, "user": self.member.id})
        self.login(self.member)
        data = self.client.get(self.url).data
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["kind"], Notification.Kind.ASSIGNED)
        self.assertEqual(data[0]["message"], "owner assigned you to ALP-1")
        self.assertEqual(data[0]["link"], f"/boards/{self.board.id}/tasks/{self.task.id}")
        self.assertFalse(data[0]["read"])

    def test_self_assignment_notifies_no_one(self):
        self.login(self.member)
        self.client.post("/api/assignments/", {"task": self.task.id, "user": self.member.id})
        self.assertEqual(Notification.objects.count(), 0)

    def test_comment_notifies_assignees_except_the_author(self):
        AssignedTask.objects.create(task=self.task, user=self.member)
        AssignedTask.objects.create(task=self.task, user=self.owner)
        self.login(self.owner)
        res = self.client.post("/api/comments/", {"task": self.task.id, "text": "please check the logs"})
        self.assertEqual(self.inbox(self.member), [Notification.Kind.COMMENT])
        self.assertEqual(self.inbox(self.owner), [])
        self.login(self.member)
        item = self.client.get(self.url).data[0]
        self.assertEqual(item["link"], f"/boards/{self.board.id}/tasks/{self.task.id}#comment-{res.data['id']}")
        self.assertEqual(item["detail"], "please check the logs")

    def test_failed_notification_rolls_back_the_assignment(self):
        self.login(self.owner)
        with patch("boards.views.notify", side_effect=RuntimeError("db down")):
            with self.assertRaises(RuntimeError):
                self.client.post("/api/assignments/", {"task": self.task.id, "user": self.member.id})
        self.assertFalse(AssignedTask.objects.filter(task=self.task, user=self.member).exists())

    def test_failed_notification_rolls_back_the_comment(self):
        AssignedTask.objects.create(task=self.task, user=self.member)
        self.login(self.owner)
        with patch("boards.views.notify", side_effect=RuntimeError("db down")):
            with self.assertRaises(RuntimeError):
                self.client.post("/api/comments/", {"task": self.task.id, "text": "hi"})
        self.assertFalse(self.task.comment_set.exists())

    def test_users_see_and_mark_only_their_own(self):
        mine = Notification.objects.create(recipient=self.member, actor=self.owner, kind=Notification.Kind.ASSIGNED, board=self.board, task=self.task)
        theirs = Notification.objects.create(recipient=self.owner, actor=self.member, kind=Notification.Kind.ASSIGNED, board=self.board, task=self.task)
        self.login(self.member)
        self.assertEqual([n["id"] for n in self.client.get(self.url).data], [mine.id])
        self.assertEqual(self.client.post(f"{self.url}{theirs.id}/read/").status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post(f"{self.url}{mine.id}/read/").status_code, status.HTTP_200_OK)
        mine.refresh_from_db()
        theirs.refresh_from_db()
        self.assertTrue(mine.read)
        self.assertFalse(theirs.read)

    def test_unread_count_and_read_all(self):
        for _ in range(3):
            Notification.objects.create(recipient=self.member, actor=self.owner, kind=Notification.Kind.ASSIGNED, board=self.board, task=self.task)
        Notification.objects.create(recipient=self.owner, actor=self.member, kind=Notification.Kind.ASSIGNED, board=self.board, task=self.task)
        self.login(self.member)
        self.assertEqual(self.client.get(f"{self.url}unread-count/").data["count"], 3)
        self.assertEqual(self.client.post(f"{self.url}read-all/").data["updated"], 3)
        self.assertEqual(self.client.get(f"{self.url}unread-count/").data["count"], 0)
        self.assertEqual(Notification.objects.filter(recipient=self.owner, read=False).count(), 1)

    def test_requires_authentication(self):
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_leaving_a_board_removes_its_notifications(self):
        Notification.objects.create(recipient=self.member, actor=self.owner, kind=Notification.Kind.ASSIGNED, board=self.board, task=self.task)
        self.login(self.member)
        row = UserBoard.objects.get(board=self.board, user=self.member)
        self.client.delete(f"/api/memberships/{row.id}/")
        self.assertEqual(Notification.objects.filter(recipient=self.member).count(), 0)


class InvitationTests(BaseSetup):
    url = "/api/invitations/"

    def invite(self, username="outsider", by=None):
        self.login(by or self.owner)
        return self.client.post(self.url, {"board": self.board.id, "username": username})

    def test_owner_invites_and_the_user_is_notified_but_not_a_member_yet(self):
        res = self.invite()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["status"], BoardInvitation.Status.PENDING)
        self.assertFalse(UserBoard.objects.filter(board=self.board, user=self.outsider).exists())
        self.login(self.outsider)
        note = self.client.get("/api/notifications/").data[0]
        self.assertEqual(note["message"], "owner wants to add you to Alpha")
        self.assertEqual(note["invitation_status"], BoardInvitation.Status.PENDING)
        self.assertIsNone(note["link"]) # board isn't visible before accepting
        self.assertEqual(self.client.get(f"/api/boards/{self.board.id}/").status_code, status.HTTP_404_NOT_FOUND)

    def test_only_the_owner_can_invite(self):
        self.assertEqual(self.invite(by=self.member).status_code, status.HTTP_403_FORBIDDEN)
        self.login(self.outsider)
        res = self.client.post(self.url, {"board": self.board.id, "username": "outsider"}) # can't invite himself in
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(BoardInvitation.objects.exists())

    def test_unknown_member_or_already_invited_user_is_rejected(self):
        self.assertEqual(self.invite("nobody").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.invite("member").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.invite().status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.invite().status_code, status.HTTP_400_BAD_REQUEST) # duplicate pending

    def test_accepting_creates_a_member_and_notifies_the_owner(self):
        invitation_id = self.invite().data["id"]
        self.login(self.outsider)
        res = self.client.post(f"{self.url}{invitation_id}/accept/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(UserBoard.objects.get(board=self.board, user=self.outsider).role, ROLE_MEMBER)
        self.assertEqual(self.client.get(f"/api/boards/{self.board.id}/").status_code, status.HTTP_200_OK)
        self.assertTrue(Notification.objects.get(recipient=self.outsider, invitation_id=invitation_id).read)
        joined = Notification.objects.get(recipient=self.owner)
        self.assertEqual(joined.kind, Notification.Kind.INVITE_ACCEPTED)

    def test_declining_creates_no_membership(self):
        invitation_id = self.invite().data["id"]
        self.login(self.outsider)
        self.assertEqual(self.client.post(f"{self.url}{invitation_id}/decline/").status_code, status.HTTP_200_OK)
        self.assertFalse(UserBoard.objects.filter(board=self.board, user=self.outsider).exists())
        self.assertFalse(Notification.objects.filter(recipient=self.owner).exists())
        self.assertEqual(self.invite().status_code, status.HTTP_201_CREATED) # can be invited again later

    def test_only_the_invited_user_can_answer(self):
        invitation_id = self.invite().data["id"]
        self.login(self.owner)
        self.assertEqual(self.client.post(f"{self.url}{invitation_id}/accept/").status_code, status.HTTP_403_FORBIDDEN)
        self.login(self.member) # can't even see it
        self.assertEqual(self.client.post(f"{self.url}{invitation_id}/accept/").status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(UserBoard.objects.filter(board=self.board, user=self.outsider).exists())

    def test_answered_invitation_cannot_be_answered_again(self):
        invitation_id = self.invite().data["id"]
        self.login(self.outsider)
        self.client.post(f"{self.url}{invitation_id}/decline/")
        self.assertEqual(self.client.post(f"{self.url}{invitation_id}/accept/").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(UserBoard.objects.filter(board=self.board, user=self.outsider).exists())

    def test_owner_cancels_and_the_invite_notification_disappears(self):
        invitation_id = self.invite().data["id"]
        self.assertEqual(self.client.post(f"{self.url}{invitation_id}/cancel/").status_code, status.HTTP_200_OK)
        self.assertFalse(Notification.objects.filter(recipient=self.outsider).exists())
        self.login(self.outsider)
        self.assertEqual(self.client.post(f"{self.url}{invitation_id}/accept/").status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_shows_received_and_sent_on_owned_boards_only(self):
        invitation_id = self.invite().data["id"]
        self.login(self.outsider)
        self.assertEqual([i["id"] for i in self.client.get(self.url).data], [invitation_id])
        self.login(self.owner)
        self.assertEqual([i["id"] for i in self.client.get(f"{self.url}?board={self.board.id}&status=pending").data], [invitation_id])
        self.login(self.member)
        self.assertEqual(self.client.get(self.url).data, [])


class DraftTests(BaseSetup):
    def test_draft_input_is_limited(self):
        self.login(self.member)
        res = self.client.post("/api/tasks/draft/", {"input": "a" * 501})
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    @patch("boards.views.draft_ticket", return_value={"title": "t", "description": "d", "priority": "MED"})
    def test_draft_is_rate_limited(self, _mock):
        self.login(self.member)
        codes = [self.client.post("/api/tasks/draft/", {"input": "fix login"}).status_code for _ in range(11)]
        self.assertEqual(codes[:10], [status.HTTP_200_OK] * 10)
        self.assertEqual(codes[10], status.HTTP_429_TOO_MANY_REQUESTS)


class RegisterTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_weak_password_is_rejected(self):
        res = self.client.post("/api/register/", {"username": "newuser", "password": "123"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_strong_password_is_accepted(self):
        res = self.client.post("/api/register/", {"username": "newuser", "password": "c0rrect-Horse-battery"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)


CLIENT_ID = "2aef16eb-5f96-451f-a356-85357a1f280e"
TENANT = "58e83dc6-1079-4dbf-9ba5-2cfed18b453f"
CONSUMERS = "9188040d-6c67-4c5b-b112-36a304b66dad" # tenant shared by personal microsoft accounts


def rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@override_settings(ENTRA_CLIENT_ID=CLIENT_ID, PASSWORD_LOGIN_ENABLED=True)
class EntraIDAuthenticationTests(APITestCase):
    # tokens are signed here with a test key that stands in for microsoft's; nothing goes over the network
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.signing_key = rsa_key()
        cls.consumers_key = rsa_key()

    def setUp(self):
        cache.clear()
        microsoft_keys._keys, microsoft_keys._fetched_at, microsoft_keys._failed_at = {}, None, None
        published = [
            self.jwk(self.signing_key, "key-1", "https://login.microsoftonline.com/{tenantid}/v2.0"),
            self.jwk(self.consumers_key, "key-consumers", f"https://login.microsoftonline.com/{CONSUMERS}/v2.0"),
        ]
        patcher = patch.object(microsoft_keys, "_fetch", return_value=published)
        patcher.start()
        self.addCleanup(patcher.stop)

    def jwk(self, private_key, kid, issuer):
        data = jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
        return {**data, "kid": kid, "use": "sig", "issuer": issuer}

    def token(self, key=None, kid="key-1", **overrides):
        now = int(time.time())
        claims = {
            "aud": CLIENT_ID, "azp": CLIENT_ID, "iss": f"https://login.microsoftonline.com/{TENANT}/v2.0", "tid": TENANT,
            "oid": "11111111-2222-3333-4444-555555555555", "scp": "access_as_user",
            "preferred_username": "teo@contoso.test", "iat": now, "nbf": now, "exp": now + 3600,
        }
        claims.update(overrides)
        claims = {k: v for k, v in claims.items() if v is not None}
        return jwt.encode(claims, key or self.signing_key, algorithm="RS256", headers={"kid": kid})

    def me(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return self.client.get("/api/me/")

    def test_first_sign_in_creates_a_local_user_without_a_password(self):
        res = self.me(self.token())
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["username"], "teo@contoso.test")
        identity = EntraIdentity.objects.get()
        self.assertEqual((identity.tenant_id, identity.object_id), (TENANT, "11111111-2222-3333-4444-555555555555"))
        self.assertFalse(identity.user.has_usable_password())

    def test_next_sign_ins_reuse_the_same_user(self):
        first = self.me(self.token()).data["id"]
        second = self.me(self.token(preferred_username="renamed@contoso.test")).data["id"]
        self.assertEqual(first, second)
        self.assertEqual(User.objects.count(), 1)

    def test_personal_account_is_accepted(self):
        token = self.token(key=self.consumers_key, kid="key-consumers", tid=CONSUMERS,
                           iss=f"https://login.microsoftonline.com/{CONSUMERS}/v2.0")
        self.assertEqual(self.me(token).status_code, status.HTTP_200_OK)

    def test_key_limited_to_personal_accounts_cannot_sign_for_another_tenant(self):
        token = self.token(key=self.consumers_key, kid="key-consumers")
        with self.assertLogs("boards.authentication", "INFO"):
            self.assertEqual(self.me(token).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_rejected_tokens(self):
        now = int(time.time())
        bad = {
            "token for another app": self.token(aud="00000000-0000-0000-0000-000000000000"),
            "issuer of another tenant": self.token(iss=f"https://login.microsoftonline.com/{CONSUMERS}/v2.0"),
            "expired": self.token(iat=now - 7200, nbf=now - 7200, exp=now - 3600),
            "forged signature": self.token(key=rsa_key()),
            "unknown key id": self.token(kid="nope"),
            "missing scope": self.token(scp="User.Read"),
            "missing oid": self.token(oid=None),
            "requested by another app": self.token(azp="00000000-0000-0000-0000-000000000000"),
        }
        for reason, token in bad.items():
            with self.subTest(reason), self.assertLogs("boards.authentication", "INFO"): # the real reason is logged
                res = self.me(token)
                self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
                self.assertEqual(res.data["detail"], "Invalid Microsoft token.") # no hint about which check failed
        self.assertEqual(User.objects.count(), 0)

    def test_existing_username_is_never_taken_over(self):
        local = User.objects.create_user("teo@contoso.test", password="pass-12345")
        res = self.me(self.token())
        self.assertEqual(res.data["username"], "teo@contoso.test-2")
        self.assertNotEqual(res.data["id"], local.id)

    def test_password_login_still_works_alongside(self):
        User.objects.create_user("local", password="pass-12345")
        access = self.client.post("/api/token/", {"username": "local", "password": "pass-12345"}).data["access"]
        self.assertEqual(self.me(access).data["username"], "local")

    def test_password_login_can_be_turned_off(self):
        User.objects.create_user("local", password="pass-12345")
        access = self.client.post("/api/token/", {"username": "local", "password": "pass-12345"}).data["access"]
        with self.settings(PASSWORD_LOGIN_ENABLED=False):
            self.assertEqual(self.client.post("/api/token/", {"username": "local", "password": "pass-12345"}).status_code, status.HTTP_404_NOT_FOUND)
            self.assertEqual(self.client.post("/api/register/", {"username": "x", "password": "Pass-12345!"}).status_code, status.HTTP_404_NOT_FOUND)
            self.assertEqual(self.me(access).status_code, status.HTTP_401_UNAUTHORIZED) # old password tokens stop working
            self.assertEqual(self.me(self.token()).status_code, status.HTTP_200_OK) # microsoft still does

    def test_keys_are_fetched_on_first_use_and_then_cached(self):
        self.me(self.token())
        self.me(self.token())
        self.assertEqual(microsoft_keys._fetch.call_count, 1)

    def test_microsoft_outage_keeps_old_keys_and_does_not_retry_every_request(self):
        self.assertEqual(self.me(self.token()).status_code, status.HTTP_200_OK) # keys cached
        microsoft_keys._fetched_at -= 2 * 60 * 60 # pretend they're older than the ttl
        microsoft_keys._fetch.side_effect = requests.ConnectionError("microsoft is down")
        microsoft_keys._fetch.reset_mock()
        with self.assertLogs("boards.authentication", "WARNING"): # the failure is logged
            for _ in range(3):
                self.assertEqual(self.me(self.token()).status_code, status.HTTP_200_OK)
        self.assertEqual(microsoft_keys._fetch.call_count, 1) # one failed try, then a pause

    def test_microsoft_unreachable_without_cached_keys(self):
        microsoft_keys._fetch.side_effect = requests.ConnectionError("microsoft is down")
        with self.assertLogs("boards.authentication", "WARNING"):
            res = self.me(self.token())
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("Can't reach Microsoft", res.data["detail"])

    def test_microsoft_tokens_rejected_when_not_configured(self):
        with self.settings(ENTRA_CLIENT_ID=""):
            res = self.me(self.token())
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("ENTRA_CLIENT_ID", res.data["detail"]) # says what to fix


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
EXE = b"MZ\x90\x00" + b"\x00" * 60


class AttachmentTests(BaseSetup):
    url = "/api/attachments/"

    def setUp(self):
        super().setUp()
        media = tempfile.mkdtemp() # every test writes to its own folder, never to backend/media
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        override = self.settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)

    def upload(self, name, content, task=None):
        return self.client.post(
            self.url,
            {"task": (task or self.task).id, "file": SimpleUploadedFile(name, content)},
            format="multipart",
        )

    def test_member_uploads_png_and_it_is_stored_under_a_generated_name(self):
        self.login(self.member)
        res = self.upload("screenshot.png", PNG)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["name"], "screenshot.png")
        self.assertEqual(res.data["content_type"], "image/png")
        self.assertEqual(res.data["size"], len(PNG))
        self.assertEqual(res.data["uploaded_by_username"], "member")
        self.assertNotIn("file", res.data) # the storage path is never returned
        attachment = TaskAttachment.objects.get()
        self.assertTrue(attachment.file.name.startswith(f"attachments/{self.board.id}/"))
        self.assertNotIn("screenshot", attachment.file.name)
        self.assertTrue(default_storage.exists(attachment.file.name))

    def test_original_name_is_cleaned(self):
        self.login(self.member)
        res = self.upload("../../evil<>.PNG", PNG)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["name"], "evil__.png")

    def test_utf8_text_file_is_accepted(self):
        self.login(self.member)
        res = self.upload("notițe.md", "# pași de reproducere\n".encode())
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["content_type"], "text/markdown")

    @override_settings(ATTACHMENT_MAX_SIZE=10)
    def test_too_large_file_is_rejected(self):
        self.login(self.member)
        res = self.upload("big.png", PNG)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(TaskAttachment.objects.exists())

    def test_disallowed_types_are_rejected(self):
        self.login(self.member)
        for name, content in [("setup.exe", EXE), ("logo.svg", b"<svg onload='alert(1)'></svg>"), ("page.html", b"<script>alert(1)</script>")]:
            with self.subTest(name=name):
                self.assertEqual(self.upload(name, content).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(TaskAttachment.objects.exists())

    def test_extension_must_match_contents(self):
        self.login(self.member)
        for name, content in [("photo.png", PDF), ("report.pdf", PNG), ("photo.png", EXE)]:
            with self.subTest(name=name):
                self.assertEqual(self.upload(name, content).status_code, status.HTTP_400_BAD_REQUEST)

    def test_binary_renamed_to_txt_is_rejected(self):
        self.login(self.member)
        self.assertEqual(self.upload("notes.txt", EXE).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.upload("notes.txt", b"\xff\xfe not utf-8").status_code, status.HTTP_400_BAD_REQUEST)

    @override_settings(ATTACHMENT_MAX_PER_TASK=1)
    def test_attachment_limit_per_task(self):
        self.login(self.member)
        self.assertEqual(self.upload("a.png", PNG).status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.upload("b.png", PNG).status_code, status.HTTP_400_BAD_REQUEST)

    def test_outsider_cannot_upload_to_another_board(self):
        self.login(self.outsider)
        res = self.upload("a.png", PNG)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(TaskAttachment.objects.exists())

    def test_member_downloads_with_original_name(self):
        self.login(self.member)
        attachment_id = self.upload("report.pdf", PDF).data["id"]
        self.login(self.owner)
        res = self.client.get(f"{self.url}{attachment_id}/download/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(b"".join(res.streaming_content), PDF)
        self.assertEqual(res["Content-Type"], "application/pdf")
        self.assertIn('attachment; filename="report.pdf"', res["Content-Disposition"])
        self.assertEqual(res["X-Content-Type-Options"], "nosniff")

    def test_outsider_cannot_see_or_download(self):
        self.login(self.member)
        attachment_id = self.upload("a.png", PNG).data["id"]
        self.login(self.outsider)
        self.assertEqual(self.client.get(f"{self.url}{attachment_id}/download/").status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(self.url).data, [])

    def test_anonymous_gets_401(self):
        self.login(self.member)
        attachment_id = self.upload("a.png", PNG).data["id"]
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(f"{self.url}{attachment_id}/download/").status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.upload("b.png", PNG).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_uploader_can_delete_and_the_file_is_removed(self):
        self.login(self.member)
        attachment_id = self.upload("a.png", PNG).data["id"]
        stored = TaskAttachment.objects.get().file.name
        with self.captureOnCommitCallbacks(execute=True): # the file is deleted after the commit
            res = self.client.delete(f"{self.url}{attachment_id}/")
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(TaskAttachment.objects.exists())
        self.assertFalse(default_storage.exists(stored))

    def test_owner_can_delete_a_members_attachment(self):
        self.login(self.member)
        attachment_id = self.upload("a.png", PNG).data["id"]
        self.login(self.owner)
        self.assertEqual(self.client.delete(f"{self.url}{attachment_id}/").status_code, status.HTTP_204_NO_CONTENT)

    def test_other_member_cannot_delete(self):
        colleague = User.objects.create_user("colleague", password="pass-12345")
        UserBoard.objects.create(board=self.board, user=colleague, role=ROLE_MEMBER)
        self.login(self.member)
        attachment_id = self.upload("a.png", PNG).data["id"]
        self.login(colleague)
        self.assertEqual(self.client.delete(f"{self.url}{attachment_id}/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(TaskAttachment.objects.exists())

    def test_deleting_the_task_removes_its_files(self):
        self.login(self.member)
        self.upload("a.png", PNG)
        stored = TaskAttachment.objects.get().file.name
        self.login(self.owner)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.delete(f"/api/tasks/{self.task.id}/")
        self.assertFalse(default_storage.exists(stored))

    def test_upload_notifies_assignees_except_the_uploader(self):
        AssignedTask.objects.create(task=self.task, user=self.member)
        AssignedTask.objects.create(task=self.task, user=self.owner)
        self.login(self.member)
        self.upload("a.png", PNG)
        self.assertEqual(list(Notification.objects.values_list("recipient__username", "kind")), [("owner", Notification.Kind.ATTACHMENT)])
        self.login(self.owner)
        self.assertEqual(self.client.get("/api/notifications/").data[0]["message"], "member attached a file to ALP-1")

    def test_failed_notification_removes_the_uploaded_file(self):
        self.login(self.member)
        with patch("boards.views.notify", side_effect=RuntimeError("db down")):
            with self.assertRaises(RuntimeError):
                self.upload("a.png", PNG)
        self.assertFalse(TaskAttachment.objects.exists())
        _, files = default_storage.listdir(f"attachments/{self.board.id}")
        self.assertEqual(files, [])

    def test_task_detail_and_list_show_the_attachments(self):
        other_task = Task.objects.create(board=self.board, status=self.column, title="U", description="", position=1)
        self.login(self.member)
        self.upload("a.png", PNG)
        self.upload("b.png", PNG, task=other_task)
        detail = self.client.get(f"/api/tasks/{self.task.id}/").data
        self.assertEqual([a["name"] for a in detail["attachments"]], ["a.png"])
        listed = self.client.get(f"{self.url}?task={other_task.id}").data
        self.assertEqual([a["name"] for a in listed], ["b.png"])
