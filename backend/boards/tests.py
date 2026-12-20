from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Board, UserBoard, Column, Task, AssignedTask, Notification, BoardInvitation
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
