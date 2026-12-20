from .models import Notification


def notify(kind, actor, board, recipients, task=None, comment=None, invitation=None):
    # the only place notifications are created. locally they're written to the db;
    # in january this is where they'll be published to service bus instead
    targets = {user for user in recipients if user.pk != actor.pk} # the author of the action isn't notified
    return Notification.objects.bulk_create([
        Notification(recipient=user, actor=actor, kind=kind, board=board, task=task, comment=comment, invitation=invitation)
        for user in sorted(targets, key=lambda u: u.pk)
    ])
