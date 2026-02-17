from django.urls import path
from django.contrib.auth import views as auth_views
from . import views


urlpatterns = [

    # ============================
    # Public
    # ============================
    path("", views.home, name="home"),
    path("get-started/", views.get_started, name="get_started"),

    # ============================
    # Auth
    # ============================
    path("register/", views.register, name="register"),

    path("login/", auth_views.LoginView.as_view(
        template_name="registration/login.html"
    ), name="login"),

    path("logout/", auth_views.LogoutView.as_view(
        next_page="home"
    ), name="logout"),

    path("control/login/", views.admin_login, name="admin_login"),

    # Password Reset
    path("password-reset/", auth_views.PasswordResetView.as_view(
        template_name="registration/password_reset_form.html"
    ), name="password_reset"),

    path("password-reset/done/", auth_views.PasswordResetDoneView.as_view(
        template_name="registration/password_reset_done.html"
    ), name="password_reset_done"),

    path("reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="registration/password_reset_confirm.html"
    ), name="password_reset_confirm"),

    path("reset/done/", auth_views.PasswordResetCompleteView.as_view(
        template_name="registration/password_reset_complete.html"
    ), name="password_reset_complete"),

    # ============================
    # Student Panel
    # ============================
    path("dashboard/", views.dashboard, name="dashboard"),
    path("profile/", views.profile, name="profile"),
    path("notifications/", views.notifications, name="notifications"),

    path("cases/new/", views.new_case, name="new_case"),
    path("cases/", views.my_cases, name="my_cases"),
    path("cases/<str:ref_code>/", views.case_detail, name="case_detail"),
    path("cases/<str:ref_code>/confirm/", views.case_confirm, name="case_confirm"),
    path("cases/<str:ref_code>/delete/", views.case_delete, name="case_delete"),
    path("cases/<str:ref_code>/edit/", views.case_edit, name="case_edit"),

    # ============================
    # Anonymous + Tracking
    # ============================
    path("anonymous/new/", views.anonymous_case_new, name="anonymous_case_new"),
    path("anonymous/success/<str:ref_code>/", views.anonymous_case_success, name="anonymous_case_success"),
    path("track/", views.track_case, name="track_case"),

    # ============================
    # Admin Panel
    # ============================
    path("control/", views.admin_dashboard, name="admin_dashboard"),

    path("control/cases/", views.admin_cases, name="admin_cases"),
    path("control/cases/<str:ref_code>/", views.admin_case_detail, name="admin_case_detail"),

    # Inbox
    path("control/inbox/", views.admin_inbox, name="admin_inbox"),
    path("control/inbox/<int:pk>/mark/<str:status>/", views.admin_inbox_mark, name="admin_inbox_mark"),
    path("control/inbox/<int:pk>/reply/", views.admin_inbox_reply, name="admin_inbox_reply"),

    # Admin Pages
    path("control/assigned/", views.admin_assigned, name="admin_assigned"),
    path("control/escalations/", views.admin_escalations, name="admin_escalations"),
    path("control/resolved/", views.admin_resolved, name="admin_resolved"),

    # Tasks
    path("control/tasks/", views.admin_tasks, name="admin_tasks"),
    path("control/tasks/new/", views.admin_task_new, name="admin_task_new"),

    path("control/communications/", views.admin_communications, name="admin_communications"),
    path("control/notes/", views.admin_notes, name="admin_notes"),
    path("control/departments/", views.admin_departments, name="admin_departments"),
    path("control/assignments/", views.admin_assignments, name="admin_assignments"),
    path("control/sla/", views.admin_sla, name="admin_sla"),
    path("control/reports/", views.admin_reports, name="admin_reports"),
    path("control/audit/", views.admin_audit, name="admin_audit"),
    path("control/users/", views.admin_users, name="admin_users"),
    path("control/settings/", views.admin_settings, name="admin_settings"),
         path("control/tasks/<int:pk>/edit/", views.admin_task_edit, name="admin_task_edit"),
     path("control/tasks/<int:pk>/delete/", views.admin_task_delete, name="admin_task_delete"),
     path("control/audit/", views.admin_audit, name="admin_audit"),
]
