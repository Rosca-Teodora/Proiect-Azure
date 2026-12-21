"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from boards.views import BoardViewSet, ColumnViewSet, TaskViewSet, UserBoardViewSet, AssignedTaskViewSet, CreateUserView, CommentViewSet, MeView, NotificationViewSet, BoardInvitationViewSet, TaskAttachmentViewSet
from boards.views import PasswordTokenObtainPairView, PasswordTokenRefreshView, PasswordTokenVerifyView

router = DefaultRouter()
router.register(r"boards", BoardViewSet)
router.register(r"columns", ColumnViewSet)
router.register(r"tasks", TaskViewSet)
router.register(r"memberships", UserBoardViewSet)
router.register(r"assignments", AssignedTaskViewSet)
router.register(r"comments", CommentViewSet)
router.register(r"notifications", NotificationViewSet, basename="notification")
router.register(r"invitations", BoardInvitationViewSet, basename="invitation")
router.register(r"attachments", TaskAttachmentViewSet, basename="attachment")

urlpatterns = [
    path('admin/', admin.site.urls),
    path("api/", include(router.urls)),
    path('api/token/', PasswordTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', PasswordTokenRefreshView.as_view(), name='token_refresh'),
    path('api/token/verify/', PasswordTokenVerifyView.as_view(), name='token_verify'),
    path('api/register/', CreateUserView.as_view(), name='register'),
    path('api/me/', MeView.as_view(), name='me')
]
