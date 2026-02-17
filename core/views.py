# core/views.py
from datetime import datetime, time, timedelta

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.db.models.functions import TruncMonth
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST, require_http_methods

from .forms import AdminTaskForm, CaseCreateForm, StudentProfileUpdateForm, StudentRegisterForm
from .models import AdminTask, AuditLog, Case, StudentProfile, SLARule

# Optional: CaseResponse
try:
    from .models import CaseResponse
    HAS_RESPONSES = True
except Exception:
    CaseResponse = None
    HAS_RESPONSES = False


# ============================
# Public Pages
# ============================

def home(request):
    return render(request, "core/index.html")


def get_started(request):
    return render(request, "core/get_started.html")


def _get_profile(request):
    try:
        return request.user.profile
    except Exception:
        return None


# ============================
# Public Anonymous Submission (NO login)
# ============================

@require_http_methods(["GET", "POST"])
def anonymous_case_new(request):
    issue_map = {k: list(v) for k, v in Case.CATEGORY_ISSUES.items()}

    if request.method == "POST":
        form = CaseCreateForm(request.POST, request.FILES)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.is_anonymous = True
            obj.status = Case.Status.SUBMITTED
            obj.save()
            return redirect("anonymous_case_success", ref_code=obj.ref_code)
    else:
        form = CaseCreateForm()

    return render(request, "core/anonymous_case_new.html", {"form": form, "issue_map": issue_map})


def anonymous_case_success(request, ref_code):
    case = get_object_or_404(Case, ref_code=ref_code, is_anonymous=True)
    return render(request, "core/anonymous_case_success.html", {"ref_code": case.ref_code})


# ============================
# Public Tracking (Anonymous + Student cases)
# ============================

@require_http_methods(["GET", "POST"])
def track_case(request):
    result = None
    code = ""

    if request.method == "POST":
        code = (request.POST.get("ref_code") or "").strip().upper()

        if not code:
            messages.error(request, "Please enter a tracking code.")
            return render(request, "core/track_case.html", {"code": code, "result": None})

        case = (
            Case.objects.select_related("student", "student__user")
            .filter(ref_code__iexact=code)
            .first()
        )
        if not case:
            messages.error(request, "No case found with that code.")
            return render(request, "core/track_case.html", {"code": code, "result": None})

        # Anonymous cases (public)
        if case.is_anonymous:
            result = {
                "kind": "anonymous",
                "ref_code": case.ref_code,
                "status": case.status,
                "case_type": case.case_type,
                "category": case.category,
                "priority": case.priority,
                "title": case.title,
                "created_at": case.created_at,
                "updated_at": case.updated_at,
            }
            return render(request, "core/track_case.html", {"code": code, "result": result})

        # Normal student cases
        user = request.user
        is_logged_in = user.is_authenticated

        is_owner = False
        if is_logged_in and hasattr(user, "profile") and case.student_id:
            is_owner = (case.student_id == user.profile.id)

        can_view_full = is_logged_in and (is_owner or user.is_staff)

        if can_view_full:
            result = {
                "kind": "student_full",
                "ref_code": case.ref_code,
                "status": case.status,
                "case_type": case.case_type,
                "category": case.category,
                "issue_type": case.issue_type,
                "priority": case.priority,
                "title": case.title,
                "created_at": case.created_at,
                "updated_at": case.updated_at,
            }
        else:
            result = {
                "kind": "student_public",
                "ref_code": case.ref_code,
                "status": case.status,
                "created_at": case.created_at,
                "updated_at": case.updated_at,
            }
            messages.info(request, "Limited view: login to see full details (only owner/admin can view full info).")

    return render(request, "core/track_case.html", {"code": code, "result": result})


# ============================
# Student Panel
# ============================

@login_required
def dashboard(request):
    if request.user.is_staff:
        return redirect("admin_dashboard")

    profile = getattr(request.user, "profile", None)
    if not profile:
        return render(request, "student/dashboard.html", {
            "total_cases": 0,
            "in_review": 0,
            "resolved": 0,
            "recent_cases": [],
        })

    qs = Case.objects.filter(student=profile)
    context = {
        "total_cases": qs.count(),
        "in_review": qs.filter(status=Case.Status.IN_REVIEW).count(),
        "resolved": qs.filter(status=Case.Status.RESOLVED).count(),
        "recent_cases": qs.order_by("-created_at")[:5],
    }
    return render(request, "student/dashboard.html", context)


@login_required
def new_case(request):
    if request.user.is_staff:
        return redirect("admin_dashboard")

    profile = _get_profile(request)
    if not profile:
        messages.error(request, "Student profile not found. Please contact admin.")
        return redirect("dashboard")

    if request.method == "POST":
        form = CaseCreateForm(request.POST, request.FILES, student_profile=profile)
        if form.is_valid():
            case = form.save()
            if case.status == Case.Status.DRAFT:
                messages.success(request, f"Draft saved. Ref: {case.ref_code}")
            else:
                messages.success(request, f"Case submitted successfully. Ref: {case.ref_code}")
            return redirect("case_detail", ref_code=case.ref_code)

        messages.error(request, "Please fix the errors below and submit again.")
    else:
        form = CaseCreateForm(student_profile=profile)

    return render(request, "student/new_case.html", {"form": form})


@login_required
def my_cases(request):
    if request.user.is_staff:
        return redirect("admin_dashboard")

    profile = _get_profile(request)
    if not profile:
        messages.error(request, "Student profile not found. Please contact admin.")
        return redirect("dashboard")

    q = (request.GET.get("q") or "").strip()
    status = (request.GET.get("status") or "").strip()
    case_type = (request.GET.get("type") or "").strip()
    date_from = (request.GET.get("from") or "").strip()
    date_to = (request.GET.get("to") or "").strip()

    qs = (
        Case.objects.filter(student=profile)
        .select_related("student")
        .order_by("-created_at")
    )
    total_all = qs.count()

    if q:
        qs = qs.filter(
            Q(ref_code__icontains=q) |
            Q(title__icontains=q) |
            Q(category__icontains=q) |
            Q(issue_type__icontains=q)
        )

    if status and status.lower() != "all":
        qs = qs.filter(status=status)

    if case_type and case_type.lower() != "all":
        qs = qs.filter(case_type=case_type)

    if date_from:
        d = parse_date(date_from)
        if d:
            qs = qs.filter(created_at__gte=datetime.combine(d, time.min))

    if date_to:
        d = parse_date(date_to)
        if d:
            qs = qs.filter(created_at__lte=datetime.combine(d, time.max))

    paginator = Paginator(qs, 10)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(request, "student/my_cases.html", {
        "page_obj": page_obj,
        "cases": page_obj.object_list,
        "total_count": qs.count(),
        "total_all": total_all,
        "q": q,
        "status": status,
        "type": case_type,
        "from": date_from,
        "to": date_to,
    })


@login_required
def case_detail(request, ref_code):
    if request.user.is_staff:
        return redirect("admin_dashboard")

    profile = _get_profile(request)
    if not profile:
        messages.error(request, "Student profile not found. Please contact admin.")
        return redirect("dashboard")

    ref_code = (ref_code or "").strip().upper()

    case = get_object_or_404(
        Case.objects.select_related("student", "student__user"),
        ref_code__iexact=ref_code,
        student=profile
    )

    # ✅ PASS ADMIN RESPONSES TO TEMPLATE
    responses = []
    if HAS_RESPONSES:
        # show newest first (or remove order_by if your model already orders)
        responses = case.responses.select_related("author").order_by("-created_at")

    return render(request, "student/case_detail.html", {
        "case": case,
        "responses": responses,
        "has_responses": HAS_RESPONSES,
    })



@login_required
@require_POST
def case_confirm(request, ref_code):
    if request.user.is_staff:
        return redirect("admin_dashboard")

    profile = _get_profile(request)
    if not profile:
        messages.error(request, "Student profile not found. Please contact admin.")
        return redirect("dashboard")

    ref_code = (ref_code or "").strip().upper()
    case = get_object_or_404(Case, ref_code__iexact=ref_code, student=profile)

    if case.status != Case.Status.DRAFT:
        messages.warning(request, "Only draft cases can be confirmed.")
        return redirect("case_detail", ref_code=case.ref_code)

    case.status = Case.Status.SUBMITTED
    case.save(update_fields=["status"])
    messages.success(request, "Case submitted successfully.")
    return redirect("case_detail", ref_code=case.ref_code)


@login_required
@require_POST
def case_delete(request, ref_code):
    if request.user.is_staff:
        return redirect("admin_dashboard")

    profile = _get_profile(request)
    if not profile:
        messages.error(request, "Student profile not found. Please contact admin.")
        return redirect("dashboard")

    ref_code = (ref_code or "").strip().upper()
    case = get_object_or_404(Case, ref_code__iexact=ref_code, student=profile)

    if case.status != Case.Status.DRAFT:
        messages.warning(request, "You cannot delete a case after submission.")
        return redirect("case_detail", ref_code=case.ref_code)

    case.delete()
    messages.success(request, "Draft case deleted.")
    return redirect("my_cases")


@login_required
def case_edit(request, ref_code):
    if request.user.is_staff:
        return redirect("admin_dashboard")

    profile = _get_profile(request)
    if not profile:
        messages.error(request, "Student profile not found. Please contact admin.")
        return redirect("dashboard")

    ref_code = (ref_code or "").strip().upper()
    case = get_object_or_404(Case, ref_code__iexact=ref_code, student=profile)

    if case.status != Case.Status.DRAFT:
        messages.warning(request, "You can only edit a draft case.")
        return redirect("case_detail", ref_code=case.ref_code)

    if request.method == "POST":
        form = CaseCreateForm(request.POST, request.FILES, instance=case, student_profile=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Draft updated successfully.")
            return redirect("case_detail", ref_code=case.ref_code)
        messages.error(request, "Please fix the errors below.")
    else:
        form = CaseCreateForm(instance=case, student_profile=profile)

    return render(request, "student/edit_case.html", {"form": form, "case": case})


@login_required
def profile(request):
    if request.user.is_staff:
        return redirect("admin_dashboard")

    try:
        profile_obj = request.user.profile
    except StudentProfile.DoesNotExist:
        messages.error(request, "Profile not found. Please contact support or re-register.")
        return redirect("dashboard")

    if request.method == "POST":
        form = StudentProfileUpdateForm(request.POST, instance=profile_obj, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Profile updated successfully.")
            return redirect("profile")
        messages.error(request, "Please fix the errors below.")
    else:
        form = StudentProfileUpdateForm(instance=profile_obj, user=request.user)

    return render(request, "student/profile.html", {"form": form})


@login_required
def notifications(request):
    if request.user.is_staff:
        return redirect("admin_dashboard")
    return render(request, "student/notifications.html")


# ============================
# Auth / Register
# ============================

def register(request):
    if request.method == "POST":
        form = StudentRegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Account created successfully.")
            if user.is_staff:
                return redirect("admin_dashboard")
            return redirect("dashboard")
        messages.error(request, "Please fix the errors below.")
    else:
        form = StudentRegisterForm()

    return render(request, "registration/register.html", {"form": form})


def admin_login(request):
    if request.user.is_authenticated:
        if request.user.is_staff:
            return redirect("admin_dashboard")
        messages.error(request, "You are not authorized to access the admin panel.")
        return redirect("dashboard")

    form = AuthenticationForm(request, data=request.POST or None)

    if request.method == "POST":
        if form.is_valid():
            user = form.get_user()
            if not user.is_staff:
                messages.error(request, "Admin access denied. Staff accounts only.")
                return redirect("login")

            login(request, user)
            messages.success(request, "Welcome to the Admin Panel.")
            return redirect("admin_dashboard")

        messages.error(request, "Invalid credentials. Please try again.")

    return render(request, "registration/admin_login.html", {"form": form})


# ============================
# Admin Panel (Staff Only)
# ============================

@staff_member_required
def admin_dashboard(request):
    qs = Case.objects.select_related("student", "student__user").all().order_by("-created_at")
    return render(request, "admin/admin_dashboard.html", {
        "stat_total": qs.count(),
        "stat_review": qs.filter(status=Case.Status.IN_REVIEW).count(),
        "stat_resolved": qs.filter(status=Case.Status.RESOLVED).count(),
        "recent_cases": qs[:8],
    })


@staff_member_required
def admin_cases(request):
    q = (request.GET.get("q") or "").strip()
    status = (request.GET.get("status") or "all").strip()
    case_type = (request.GET.get("type") or "all").strip()
    page = request.GET.get("page") or 1

    qs = Case.objects.select_related("student", "student__user").all()

    if q:
        qs = qs.filter(
            Q(ref_code__icontains=q)
            | Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(category__icontains=q)
            | Q(department__icontains=q)
            | Q(location__icontains=q)
            | Q(student__reg_no__icontains=q)
            | Q(student__full_name__icontains=q)
            | Q(student__user__username__icontains=q)
            | Q(student__user__email__icontains=q)
        )

    status_map = {
        "received": "RECEIVED",
        "in_review": "IN_REVIEW",
        "resolved": "RESOLVED",
        "rejected": "REJECTED",
        "submitted": "SUBMITTED",
        "draft": "DRAFT",
    }
    if status.lower() != "all":
        db_status = status_map.get(status.lower(), status.upper())
        qs = qs.filter(status=db_status)
        status = db_status

    if case_type.lower() != "all":
        qs = qs.filter(case_type=case_type)

    qs = qs.order_by("-created_at")

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(page)

    return render(request, "admin/admin_cases.html", {
        "page_obj": page_obj,
        "total_cases": qs.count(),
        "q": q,
        "status": status,
        "type": case_type,
    })


@staff_member_required
def admin_case_detail(request, ref_code):
    ref_code = (ref_code or "").strip().upper()
    case = get_object_or_404(
        Case.objects.select_related("student", "student__user"),
        ref_code__iexact=ref_code,
    )

    if request.method == "GET" and case.status == Case.Status.SUBMITTED:
        case.status = Case.Status.IN_REVIEW
        case.save(update_fields=["status", "updated_at"])
        case.refresh_from_db(fields=["status", "updated_at"])

    responses = case.responses.select_related("author").all() if HAS_RESPONSES else []

    if request.method == "POST":
        new_status = (request.POST.get("status") or "").strip().upper()
        response_text = (request.POST.get("response") or "").strip()

        allowed_status = {k for k, _ in Case.Status.choices}
        if new_status and new_status not in allowed_status:
            messages.error(request, "Invalid status.")
            return redirect("admin_case_detail", ref_code=case.ref_code)

        changed = False

        if new_status and new_status != case.status:
            case.status = new_status
            case.save(update_fields=["status", "updated_at"])
            changed = True

        if response_text:
            if not HAS_RESPONSES:
                messages.error(request, "CaseResponse model is missing. Add it + migrate.")
                return redirect("admin_case_detail", ref_code=case.ref_code)

            CaseResponse.objects.create(
                case=case,
                author=request.user,
                author_name=request.user.get_full_name() or request.user.username,
                message=response_text,
            )
            changed = True

        messages.success(request, "Saved successfully." if changed else "No changes to save.")
        return redirect("admin_case_detail", ref_code=case.ref_code)

    return render(request, "admin/admin_case_detail.html", {"case": case, "responses": responses})


@staff_member_required
def admin_inbox(request):
    return render(request, "admin/admin_inbox.html", {
        "messages": [],
        "page_obj": None,
        "inbox_count": 0,
        "selected": None,
    })


@staff_member_required
def admin_inbox_mark(request, pk, status):
    messages.success(request, f"Message #{pk} marked as {status}.")
    return redirect("admin_inbox")


@staff_member_required
def admin_inbox_reply(request, pk):
    messages.success(request, f"Reply sent for message #{pk}.")
    return redirect("admin_inbox")


@staff_member_required
def admin_assigned(request):
    q = (request.GET.get("q") or "").strip()
    status = (request.GET.get("status") or "all").strip().lower()
    page = request.GET.get("page") or 1

    qs = (
        Case.objects.filter(tasks__assigned_to=request.user)
        .select_related("student", "student__user")
        .distinct()
    )

    if q:
        qs = qs.filter(
            Q(ref_code__icontains=q)
            | Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(category__icontains=q)
            | Q(student__reg_no__icontains=q)
            | Q(student__full_name__icontains=q)
            | Q(student__user__username__icontains=q)
            | Q(student__user__email__icontains=q)
        )

    status_map = {
        "received": "RECEIVED",
        "in_review": "IN_REVIEW",
        "resolved": "RESOLVED",
        "rejected": "REJECTED",
        "submitted": "SUBMITTED",
        "draft": "DRAFT",
    }
    if status != "all":
        db_status = status_map.get(status, status.upper())
        qs = qs.filter(status=db_status)

    qs = qs.order_by("-created_at")

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(page)

    return render(request, "admin/admin_assigned.html", {
        "page_obj": page_obj,
        "assigned_cases": page_obj.object_list,
        "assigned_count": qs.count(),
        "q": q,
        "status": status,
    })


@staff_member_required
def admin_escalations(request):
    q = (request.GET.get("q") or "").strip()
    priority = (request.GET.get("priority") or "").strip().lower()
    page = request.GET.get("page") or 1

    qs = (
        Case.objects.select_related("student", "student__user")
        .exclude(status=Case.Status.RESOLVED)
        .filter(priority__in=[Case.Priority.HIGH, Case.Priority.URGENT])
    )

    if q:
        qs = qs.filter(
            Q(ref_code__icontains=q)
            | Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(category__icontains=q)
            | Q(student__reg_no__icontains=q)
            | Q(student__full_name__icontains=q)
            | Q(student__user__username__icontains=q)
            | Q(student__user__email__icontains=q)
        )

    if priority == "high":
        qs = qs.filter(priority=Case.Priority.HIGH)
    elif priority == "urgent":
        qs = qs.filter(priority=Case.Priority.URGENT)
    elif priority:
        qs = qs.none()

    qs = qs.order_by("-updated_at", "-created_at")

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(page)

    return render(request, "admin/admin_escalations.html", {
        "page_obj": page_obj,
        "escalations_count": qs.count(),
        "q": q,
    })


@staff_member_required
def admin_resolved(request):
    q = (request.GET.get("q") or "").strip()
    page = request.GET.get("page") or 1

    qs = Case.objects.select_related("student", "student__user").filter(status=Case.Status.RESOLVED)

    if q:
        qs = qs.filter(
            Q(ref_code__icontains=q)
            | Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(category__icontains=q)
            | Q(case_type__icontains=q)
            | Q(student__reg_no__icontains=q)
            | Q(student__full_name__icontains=q)
            | Q(student__user__username__icontains=q)
            | Q(student__user__email__icontains=q)
        )

    qs = qs.order_by("-updated_at", "-created_at")

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(page)

    return render(request, "admin/admin_resolved.html", {
        "page_obj": page_obj,
        "resolved_count": qs.count(),
        "q": q,
    })


@staff_member_required
def admin_tasks(request):
    q = (request.GET.get("q") or "").strip()
    status = (request.GET.get("status") or "").strip()
    priority = (request.GET.get("priority") or "").strip()
    page = request.GET.get("page") or 1

    qs = AdminTask.objects.select_related("case", "assigned_to").all()

    if q:
        qs = qs.filter(
            Q(title__icontains=q)
            | Q(notes__icontains=q)
            | Q(case__ref_code__icontains=q)
            | Q(assigned_to__username__icontains=q)
            | Q(assigned_to__email__icontains=q)
            | Q(assigned_to__first_name__icontains=q)
            | Q(assigned_to__last_name__icontains=q)
        )

    if status:
        qs = qs.filter(status=status)
    if priority:
        qs = qs.filter(priority=priority)

    qs = qs.order_by("-created_at")

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(page)

    return render(request, "admin/admin_tasks.html", {
        "page_obj": page_obj,
        "tasks": page_obj.object_list,
        "tasks_count": qs.count(),
        "q": q,
        "status": status,
        "priority": priority,
    })


# --- Task CRUD (fixes your admin_task_edit missing error) ---

@staff_member_required
def admin_task_new(request):
    if request.method == "POST":
        form = AdminTaskForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Task created successfully.")
            return redirect("admin_tasks")
        messages.error(request, "Please fix the errors below.")
    else:
        form = AdminTaskForm()

    return render(request, "admin/admin_task_new.html", {"form": form})


@staff_member_required
def admin_task_edit(request, pk):
    task = get_object_or_404(AdminTask, pk=pk)

    if request.method == "POST":
        form = AdminTaskForm(request.POST, instance=task)
        if form.is_valid():
            form.save()
            messages.success(request, "Task updated successfully.")
            return redirect("admin_tasks")
        messages.error(request, "Please fix the errors below.")
    else:
        form = AdminTaskForm(instance=task)

    return render(request, "admin/admin_task_edit.html", {"form": form, "task": task})


@staff_member_required
@require_POST
def admin_task_delete(request, pk):
    task = get_object_or_404(AdminTask, pk=pk)
    task.delete()
    messages.success(request, "Task deleted successfully.")
    return redirect("admin_tasks")


# --- Simple placeholder pages ---

@staff_member_required
def admin_communications(request):
    return render(request, "admin/admin_communications.html", {"threads": [], "threads_count": 0})


@staff_member_required
def admin_notes(request):
    return render(request, "admin/admin_notes.html", {"notes": [], "notes_count": 0})


@staff_member_required
def admin_departments(request):
    return render(request, "admin/admin_departments.html", {"departments": [], "departments_count": 0})


@staff_member_required
def admin_assignments(request):
    return render(request, "admin/admin_assignments.html", {"assignments": [], "assignments_count": 0})


@staff_member_required
def admin_users(request):
    return render(request, "admin/admin_users.html")


@staff_member_required
def admin_settings(request):
    return render(request, "admin/admin_settings.html")


# ============================
# Admin Audit (REAL DATA)
# ============================

@staff_member_required
def admin_audit(request):
    q = (request.GET.get("q") or "").strip()

    audit_logs = AuditLog.objects.select_related("user").all()

    if q:
        audit_logs = audit_logs.filter(
            Q(user__username__icontains=q)
            | Q(action__icontains=q)
            | Q(object_type__icontains=q)
            | Q(object_id__icontains=q)
            | Q(object_label__icontains=q)
            | Q(details__icontains=q)
        )

    audit_logs = audit_logs.order_by("-created_at")[:500]

    return render(request, "admin/admin_audit.html", {
        "audit_logs": audit_logs,
        "audit_count": audit_logs.count(),
        "q": q,
    })


# ============================
# Admin Reports (REAL DATA)
# ============================

@staff_member_required
def admin_reports(request):
    qs = Case.objects.all()

    total_cases = qs.count()
    submitted = qs.filter(status=Case.Status.SUBMITTED).count()
    in_review = qs.filter(status=Case.Status.IN_REVIEW).count()
    resolved = qs.filter(status=Case.Status.RESOLVED).count()
    rejected = qs.filter(status=Case.Status.REJECTED).count()
    draft = qs.filter(status=Case.Status.DRAFT).count()

    escalated = qs.exclude(status=Case.Status.RESOLVED).filter(
        priority__in=[Case.Priority.HIGH, Case.Priority.URGENT]
    ).count()

    status_data = qs.values("status").annotate(count=Count("id")).order_by("status")
    status_labels = [x["status"].replace("_", " ").title() for x in status_data]
    status_counts = [x["count"] for x in status_data]

    category_data = qs.values("category").annotate(count=Count("id")).order_by("-count")
    category_labels = [x["category"] or "Unspecified" for x in category_data]
    category_counts = [x["count"] for x in category_data]

    priority_data = qs.values("priority").annotate(count=Count("id")).order_by("priority")
    priority_labels = [x["priority"].title() if x["priority"] else "Unspecified" for x in priority_data]
    priority_counts = [x["count"] for x in priority_data]

    monthly_data = qs.annotate(m=TruncMonth("created_at")).values("m").annotate(count=Count("id")).order_by("m")
    month_labels = [(x["m"] or timezone.now()).strftime("%b %Y") for x in monthly_data]
    month_counts = [x["count"] for x in monthly_data]

    return render(request, "admin/admin_reports.html", {
        "report_total": total_cases,
        "report_submitted": submitted,
        "report_in_review": in_review,
        "report_resolved": resolved,
        "report_rejected": rejected,
        "report_draft": draft,
        "report_escalated": escalated,

        "status_labels": status_labels,
        "status_counts": status_counts,

        "category_labels": category_labels,
        "category_counts": category_counts,

        "priority_labels": priority_labels,
        "priority_counts": priority_counts,

        "month_labels": month_labels,
        "month_counts": month_counts,
    })


# ============================
# Admin SLA (REAL DATA)
# ============================

@staff_member_required
def admin_sla(request):
    """
    SLA uses SLARule.response_time (hours) per category.
    Shows cases that are not resolved/rejected.
    """
    open_cases = Case.objects.exclude(status__in=[Case.Status.RESOLVED, Case.Status.REJECTED]).order_by("-created_at")

    enriched = []
    now = timezone.now()

    for c in open_cases:
        rule = SLARule.objects.filter(active=True, category=c.category).first()
        if not rule:
            enriched.append({
                "case": c,
                "sla_hours": None,
                "due_at": None,
                "is_breached": False,
            })
            continue

        due_at = c.created_at + timedelta(hours=rule.response_time)
        enriched.append({
            "case": c,
            "sla_hours": rule.response_time,
            "due_at": due_at,
            "is_breached": now > due_at,
        })

    return render(request, "admin/admin_sla.html", {"rows": enriched})
