from django.db import models
from django.contrib.auth.models import User
from django.core.validators import RegexValidator
from django.core.exceptions import ValidationError
from django.utils import timezone
import secrets


class StudentProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")

    reg_no = models.CharField(
        max_length=50,
        unique=True,
        db_index=True,
        validators=[
            RegexValidator(
                regex=r"^\d{6,20}$",
                message="Registration number must be digits only (e.g., 230242467801).",
            )
        ],
    )

    full_name = models.CharField(max_length=120)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if self.reg_no:
            self.reg_no = self.reg_no.strip()
        if self.full_name:
            self.full_name = " ".join(self.full_name.strip().split())
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.full_name} ({self.reg_no})"


class Case(models.Model):
    class CaseType(models.TextChoices):
        COMPLAINT = "Complaint", "Complaint"
        RECOMMENDATION = "Recommendation", "Recommendation"

    class Category(models.TextChoices):
        ACADEMIC = "ACADEMIC", "Academic"
        FINANCE = "FINANCE", "Finance"
        DISCIPLINE = "DISCIPLINE", "Discipline"
        SERVICES = "SERVICES", "Services"
        OTHER = "OTHER", "Other"

    class IssueType(models.TextChoices):
        # Academic
        RESULT_NOT_SEEN = "RESULT_NOT_SEEN", "My result is not seen"
        MARKS_WRONG = "MARKS_WRONG", "My marks are wrong"
        MISSING_CA = "MISSING_CA", "CA marks missing"
        EXAM_MALPRACTICE = "EXAM_MALPRACTICE", "Unfair examination / exam misconduct"
        COURSE_NOT_REGISTERED = "COURSE_NOT_REGISTERED", "Course not appearing / registration issue"
        OTHER_ACADEMIC = "OTHER_ACADEMIC", "Other academic issue"

        # Finance
        FEES_NOT_REFLECTED = "FEES_NOT_REFLECTED", "Fees payment not reflected"
        WRONG_BILLING = "WRONG_BILLING", "Wrong billing / invoice"
        RECEIPT_ISSUE = "RECEIPT_ISSUE", "Receipt / payment receipt issue"
        REFUND_ISSUE = "REFUND_ISSUE", "Refund issue"
        OTHER_FINANCE = "OTHER_FINANCE", "Other finance issue"

        # Discipline
        UNFAIR_TREATMENT = "UNFAIR_TREATMENT", "Unfair treatment / bias"
        HARASSMENT = "HARASSMENT", "Harassment / misconduct"
        THREATS = "THREATS", "Threats / intimidation"
        RULES_ENFORCEMENT = "RULES_ENFORCEMENT", "Rules enforcement issue"
        OTHER_DISCIPLINE = "OTHER_DISCIPLINE", "Other discipline issue"

        # Services
        ID_CARD = "ID_CARD", "Student ID / card issue"
        CLEARANCE = "CLEARANCE", "Clearance / letters"
        TIMETABLE = "TIMETABLE", "Timetable / schedule issue"
        IT_SUPPORT = "IT_SUPPORT", "IT / system support"
        OTHER_SERVICES = "OTHER_SERVICES", "Other service issue"

        # Other
        GENERAL = "GENERAL", "General issue"
        OTHER = "OTHER", "Other"

    class Priority(models.TextChoices):
        LOW = "Low", "Low"
        NORMAL = "Normal", "Normal"
        HIGH = "High", "High"
        URGENT = "Urgent", "Urgent"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted"
        RECEIVED = "RECEIVED", "Received"        # ✅ added (your template uses it)
        IN_REVIEW = "IN_REVIEW", "In Review"
        RESOLVED = "RESOLVED", "Resolved"
        REJECTED = "REJECTED", "Rejected"

    CATEGORY_ISSUES = {
        "ACADEMIC": {
            "RESULT_NOT_SEEN", "MARKS_WRONG", "MISSING_CA",
            "EXAM_MALPRACTICE", "COURSE_NOT_REGISTERED", "OTHER_ACADEMIC",
        },
        "FINANCE": {
            "FEES_NOT_REFLECTED", "WRONG_BILLING", "RECEIPT_ISSUE",
            "REFUND_ISSUE", "OTHER_FINANCE",
        },
        "DISCIPLINE": {
            "UNFAIR_TREATMENT", "HARASSMENT", "THREATS",
            "RULES_ENFORCEMENT", "OTHER_DISCIPLINE",
        },
        "SERVICES": {
            "ID_CARD", "CLEARANCE", "TIMETABLE", "IT_SUPPORT", "OTHER_SERVICES",
        },
        "OTHER": {"GENERAL", "OTHER"},
    }

    # anonymity
    is_anonymous = models.BooleanField(default=False, db_index=True)

    # student optional
    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cases",
    )

    ref_code = models.CharField(max_length=20, unique=True, blank=True, db_index=True)

    case_type = models.CharField(
        max_length=20,
        choices=CaseType.choices,
        default=CaseType.COMPLAINT,
        db_index=True,
    )

    category = models.CharField(
        max_length=30,
        choices=Category.choices,
        default=Category.ACADEMIC,
        db_index=True,
    )

    issue_type = models.CharField(
        max_length=50,
        choices=IssueType.choices,
        blank=True,
        null=True,
        db_index=True,
    )

    priority = models.CharField(
        max_length=10,
        choices=Priority.choices,
        blank=True,
        null=True,
        db_index=True,
    )

    # ✅ added because your template displays them
    department = models.CharField(max_length=120, blank=True, null=True, db_index=True)
    location = models.CharField(max_length=120, blank=True, null=True)

    title = models.CharField(max_length=120)
    description = models.TextField(max_length=1200)

    attachment = models.FileField(
        upload_to="cases/attachments/",
        blank=True,
        null=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        # Anonymous must not link student
        if self.is_anonymous and self.student_id is not None:
            raise ValidationError({"student": "Anonymous cases must not be linked to a student."})

        # Recommendation: no complaint-only rules
        if self.case_type == self.CaseType.RECOMMENDATION:
            return

        # Complaint checks only when not draft
        if self.case_type == self.CaseType.COMPLAINT and self.status != self.Status.DRAFT:
            if not self.issue_type:
                raise ValidationError({"issue_type": "Issue type is required for complaints."})
            if not self.priority:
                raise ValidationError({"priority": "Priority is required for complaints."})

            allowed = self.CATEGORY_ISSUES.get(self.category, set())
            if allowed and self.issue_type not in allowed:
                raise ValidationError({"issue_type": "Selected issue type does not match the category."})

    @staticmethod
    def _generate_ref_code() -> str:
        year = timezone.now().year
        token = secrets.token_hex(3).upper()
        return f"DIS-{year}-{token}"

    def save(self, *args, **kwargs):
        if self.title:
            self.title = " ".join(self.title.strip().split())
        if self.description:
            self.description = self.description.strip()

        # Enforce anonymity
        if self.is_anonymous:
            self.student = None

        # Recommendations cannot have complaint-only fields
        if self.case_type == self.CaseType.RECOMMENDATION:
            self.issue_type = None
            self.priority = None

        # Generate ref_code
        if not self.ref_code:
            code = self._generate_ref_code()
            while Case.objects.filter(ref_code=code).exists():
                code = self._generate_ref_code()
            self.ref_code = code

        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.ref_code} - {self.title}"





class AdminTask(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In Progress"
        DONE = "done", "Done"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"

    title = models.CharField(max_length=150)
    notes = models.TextField(blank=True)

    case = models.ForeignKey(
        "Case",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tasks",
    )

    assigned_to = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admin_tasks",
    )

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)
    priority = models.CharField(max_length=20, choices=Priority.choices, default=Priority.NORMAL, db_index=True)

    due_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title




        

class CaseResponse(models.Model):
    case = models.ForeignKey("Case", on_delete=models.CASCADE, related_name="responses")
    author = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    author_name = models.CharField(max_length=120, blank=True, default="")
    message = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]



class AuditLog(models.Model):
    ACTION_CHOICES = [
        ("create", "Create"),
        ("update", "Update"),
        ("delete", "Delete"),
        ("assign", "Assign"),
        ("status_change", "Status Change"),
        ("login", "Login"),
        ("logout", "Logout"),
    ]

    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=30, choices=ACTION_CHOICES)
    object_type = models.CharField(max_length=80)        # e.g. "Case", "AdminTask"
    object_id = models.CharField(max_length=50, blank=True, default="")
    object_label = models.CharField(max_length=255)      # e.g. "CASE-AB12", "Task: Call student"
    details = models.TextField(blank=True, default="")   # optional extra info
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.created_at} - {self.user} - {self.action} - {self.object_label}"







class SLARule(models.Model):
    category = models.CharField(max_length=100, unique=True, db_index=True)
    response_time = models.PositiveIntegerField(default=24)     # hours
    resolution_time = models.PositiveIntegerField(default=72)   # hours
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category"]

    def __str__(self):
        return f"{self.category} ({self.response_time}h / {self.resolution_time}h)"



        