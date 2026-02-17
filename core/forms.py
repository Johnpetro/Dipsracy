from __future__ import annotations

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import transaction
import re
from .models import StudentProfile, Case, AdminTask



# =========================
# Constants / Rules
# =========================
REGNO_REGEX = r"^\d{6,20}$"
REGNO_EXAMPLE = "230242467801"

FULLNAME_MIN_LEN = 3
FULLNAME_REGEX = r"^[A-Za-z\s\-']+$"

TITLE_MIN_LEN = 5
TITLE_MAX_LEN_CASE = 120
DESC_MIN_LEN = 20
DESC_MAX_LEN = 1200

ALLOWED_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_MIME = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
}
MAX_FILE_SIZE_MB = 10


def _clean_spaces(s: str) -> str:
    return " ".join((s or "").strip().split())


def _lower(s: str) -> str:
    return (s or "").strip().lower()


# =========================
# Student Register
# =========================
class StudentRegisterForm(UserCreationForm):
    full_name = forms.CharField(
        max_length=120,
        required=True,
        widget=forms.TextInput(attrs={"placeholder": "e.g., John Doe"}),
    )

    reg_no = forms.CharField(
        max_length=50,
        required=True,
        widget=forms.TextInput(attrs={"placeholder": f"e.g., {REGNO_EXAMPLE}"}),
    )

    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={"placeholder": "e.g., student@dit.ac.tz"}),
    )

    class Meta:
        model = User
        fields = ("full_name", "reg_no", "email", "password1", "password2")

    def clean_full_name(self):
        name = _clean_spaces(self.cleaned_data.get("full_name"))
        if len(name) < FULLNAME_MIN_LEN:
            raise ValidationError(f"Full name must be at least {FULLNAME_MIN_LEN} characters.")
        if not re.match(FULLNAME_REGEX, name):
            raise ValidationError("Full name contains invalid characters.")
        return name

    def clean_reg_no(self):
        reg = (self.cleaned_data.get("reg_no") or "").strip()
        if not reg:
            raise ValidationError("Registration number is required.")
        if not re.match(REGNO_REGEX, reg):
            raise ValidationError(f"Registration number must be digits only (e.g., {REGNO_EXAMPLE}).")
        if StudentProfile.objects.filter(reg_no__iexact=reg).exists():
            raise ValidationError("This registration number is already used.")
        return reg

    def clean_email(self):
        email = _lower(self.cleaned_data.get("email"))
        if not email:
            raise ValidationError("Email is required.")
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("This email is already registered.")
        return email

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)

        email = _lower(self.cleaned_data["email"])
        full_name = _clean_spaces(self.cleaned_data["full_name"])
        reg_no = (self.cleaned_data["reg_no"] or "").strip()

        user.username = email
        user.email = email

        parts = full_name.split()
        user.first_name = parts[0] if parts else ""
        user.last_name = " ".join(parts[1:]) if len(parts) > 1 else ""

        if commit:
            user.save()
            StudentProfile.objects.create(user=user, reg_no=reg_no, full_name=full_name)

        return user


# =========================
# Student Profile Update
# =========================
class StudentProfileUpdateForm(forms.ModelForm):
    email = forms.EmailField(required=True)
    full_name = forms.CharField(max_length=120, required=True)

    class Meta:
        model = StudentProfile
        fields = ["reg_no"]

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)

        if self.user:
            self.fields["email"].initial = self.user.email
            self.fields["full_name"].initial = self.instance.full_name or self.user.get_full_name()

    def clean_full_name(self):
        name = _clean_spaces(self.cleaned_data.get("full_name"))
        if len(name) < FULLNAME_MIN_LEN:
            raise ValidationError(f"Full name must be at least {FULLNAME_MIN_LEN} characters.")
        if not re.match(FULLNAME_REGEX, name):
            raise ValidationError("Full name contains invalid characters.")
        return name

    def clean_reg_no(self):
        reg = (self.cleaned_data.get("reg_no") or "").strip()
        if not reg:
            raise ValidationError("Registration number is required.")
        if not re.match(REGNO_REGEX, reg):
            raise ValidationError(f"Registration number must be digits only (e.g., {REGNO_EXAMPLE}).")

        qs = StudentProfile.objects.filter(reg_no__iexact=reg)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError("This registration number is already used.")
        return reg

    def clean_email(self):
        email = _lower(self.cleaned_data.get("email"))
        if not email:
            raise ValidationError("Email is required.")

        if self.user and email == _lower(self.user.email):
            return email

        qs = User.objects.filter(email__iexact=email)
        if self.user:
            qs = qs.exclude(pk=self.user.pk)
        if qs.exists():
            raise ValidationError("This email is already registered.")
        return email

    def save(self, commit=True):
        profile = super().save(commit=False)

        full_name = _clean_spaces(self.cleaned_data["full_name"])
        profile.full_name = full_name

        if commit:
            profile.save()
            if self.user:
                self.user.email = _lower(self.cleaned_data["email"])
                parts = full_name.split()
                self.user.first_name = parts[0] if parts else ""
                self.user.last_name = " ".join(parts[1:]) if len(parts) > 1 else ""
                self.user.save()

        return profile


# =========================
# Case Create / Submit
# =========================
class CaseCreateForm(forms.ModelForm):
    """
    Updates included:
    - Filters issue_type choices based on selected category (ACADEMIC/FINANCE/...)
    - Keeps backend validation: issue_type must match category on submit
    - Recommendation clears complaint-only fields
    - Draft does NOT require complaint-only fields
    """

    submit_as = forms.ChoiceField(
        choices=(("draft", "Save as Draft"), ("submit", "Submit")),
        initial="submit",
        required=False,
        widget=forms.HiddenInput(),
    )

    consent = forms.BooleanField(required=False)

    is_anonymous = forms.BooleanField(
        required=False,
        label="Submit anonymously",
    )

    class Meta:
        model = Case
        fields = [
            "case_type",
            "category",
            "issue_type",
            "priority",
            "title",
            "description",
            "attachment",
            "is_anonymous",
        ]

    def __init__(self, *args, **kwargs):
        self.student_profile = kwargs.pop("student_profile", None)
        super().__init__(*args, **kwargs)

        # complaint-only required is enforced in clean() depending on submit_as
        self.fields["issue_type"].required = False
        self.fields["priority"].required = False

        # --- Filter issue_type dropdown by selected category ---
        selected_category = (
            self.data.get("category")
            or self.initial.get("category")
            or getattr(self.instance, "category", None)
        )

        allowed = Case.CATEGORY_ISSUES.get(selected_category, set())

        # Always start with a placeholder
        base_choices = list(Case.IssueType.choices)

        if selected_category and allowed:
            filtered = [("", "Select issue type")]
            for key, label in base_choices:
                if key in allowed:
                    filtered.append((key, label))
            self.fields["issue_type"].choices = filtered
        else:
            self.fields["issue_type"].choices = [("", "Select category first")]

    def clean_title(self):
        title = _clean_spaces(self.cleaned_data.get("title"))
        if title and len(title) < TITLE_MIN_LEN:
            raise ValidationError(f"Title must be at least {TITLE_MIN_LEN} characters.")
        if title and len(title) > TITLE_MAX_LEN_CASE:
            raise ValidationError(f"Title must be {TITLE_MAX_LEN_CASE} characters or less.")
        return title

    def clean_description(self):
        desc = (self.cleaned_data.get("description") or "").strip()
        if desc and len(desc) < DESC_MIN_LEN:
            raise ValidationError(f"Description must be at least {DESC_MIN_LEN} characters.")
        if desc and len(desc) > DESC_MAX_LEN:
            raise ValidationError(f"Description must be {DESC_MAX_LEN} characters or less.")
        return desc

    def clean_attachment(self):
        f = self.cleaned_data.get("attachment")
        if not f:
            return f

        name = (f.name or "").lower()
        ext = "." + name.split(".")[-1] if "." in name else ""

        if ext not in ALLOWED_EXT:
            raise ValidationError("Attachment must be a PDF or an image (JPG/PNG/WEBP).")

        ct = getattr(f, "content_type", None)
        if ct and ct not in ALLOWED_MIME:
            raise ValidationError("Invalid file type. Only PDF and images are allowed.")

        if f.size > MAX_FILE_SIZE_MB * 1024 * 1024:
            raise ValidationError(f"File too large. Max allowed size is {MAX_FILE_SIZE_MB}MB.")

        return f

    def clean(self):
        cleaned = super().clean()

        submit_as = (cleaned.get("submit_as") or "submit").strip().lower()
        is_submit = submit_as == "submit"

        case_type = cleaned.get("case_type")
        category = cleaned.get("category")
        issue_type = cleaned.get("issue_type")
        priority = cleaned.get("priority")

        # Recommendation: no complaint-only fields
        if case_type == Case.CaseType.RECOMMENDATION:
            cleaned["issue_type"] = None
            cleaned["priority"] = None
            return cleaned

        # Complaint submit requirements
        if is_submit:
            if not cleaned.get("consent"):
                self.add_error("consent", "Consent is required to submit a case.")

            if not issue_type:
                self.add_error("issue_type", "Issue type is required for complaints.")
            if not priority:
                self.add_error("priority", "Priority is required for complaints.")

            allowed = Case.CATEGORY_ISSUES.get(category, set())
            if issue_type and allowed and issue_type not in allowed:
                self.add_error("issue_type", "Selected issue type does not match the category.")

        return cleaned

    def save(self, commit=True):
        obj = super().save(commit=False)

        # Link student unless anonymous
        if obj.is_anonymous:
            obj.student = None
        else:
            if self.student_profile and not obj.student_id:
                obj.student = self.student_profile

        submit_as = (self.cleaned_data.get("submit_as") or "submit").strip().lower()
        obj.status = Case.Status.SUBMITTED if submit_as == "submit" else Case.Status.DRAFT

        # Recommendation clears complaint-only fields
        if obj.case_type == Case.CaseType.RECOMMENDATION:
            obj.issue_type = None
            obj.priority = None

        if commit:
            obj.save()

        return obj



class AdminTaskForm(forms.ModelForm):
    due_at = forms.DateTimeField(
        required=True,  # ✅ now compulsory
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local", "class": "form-control"}
        ),
        error_messages={"required": "Due date/time is required."},
    )

    class Meta:
        model = AdminTask
        fields = ["title", "case", "assigned_to", "priority", "due_at", "notes"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control", "placeholder": "Task title..."}),
            "case": forms.Select(attrs={"class": "form-select"}),
            "assigned_to": forms.Select(attrs={"class": "form-select"}),
            "priority": forms.Select(attrs={"class": "form-select"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 4, "placeholder": "Notes (optional)..."}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # ✅ Required fields
        self.fields["title"].required = True
        self.fields["case"].required = True
        self.fields["assigned_to"].required = True
        self.fields["priority"].required = True

        # ✅ Notes is optional
        self.fields["notes"].required = False

        # nicer dropdown placeholders
        self.fields["case"].empty_label = "Select a case (required)"
        self.fields["assigned_to"].empty_label = "Select admin (required)"
        self.fields["priority"].empty_label = "Select priority (required)"

    def save(self, commit=True):
        task = super().save(commit=False)

        # ✅ Automatically copy status from linked case
        if task.case:
            task.status = task.case.status

        if commit:
            task.save()
            self.save_m2m()
        return task
