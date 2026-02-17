# core/signals.py
from django.db.models.signals import post_save, post_delete, pre_save
from django.dispatch import receiver

from .models import AuditLog, Case, AdminTask, StudentProfile, CaseResponse
from .middleware import get_current_user


def _make_label(instance):
    if isinstance(instance, Case):
        return f"Case {instance.ref_code}"
    if isinstance(instance, AdminTask):
        return f"Task: {instance.title}"
    if isinstance(instance, StudentProfile):
        return f"Student: {instance.full_name} ({instance.reg_no})"
    if isinstance(instance, CaseResponse):
        return f"CaseResponse for {instance.case.ref_code}"
    return str(instance)


def _log(action, instance, details=""):
    user = get_current_user()
    if user is not None and getattr(user, "is_authenticated", False) is False:
        user = None

    AuditLog.objects.create(
        user=user,
        action=action,
        object_type=instance.__class__.__name__,
        object_id=str(getattr(instance, "id", "")),
        object_label=_make_label(instance),
        details=details or "",
    )


# ----------------------------
# Case: detect status change
# ----------------------------
@receiver(pre_save, sender=Case)
def case_pre_save(sender, instance: Case, **kwargs):
    if not instance.pk:
        instance._old_status = None
        return
    try:
        old = Case.objects.get(pk=instance.pk)
        instance._old_status = old.status
    except Case.DoesNotExist:
        instance._old_status = None


@receiver(post_save, sender=Case)
def case_saved(sender, instance: Case, created, **kwargs):
    if created:
        _log("create", instance)
    else:
        # status change logging
        old_status = getattr(instance, "_old_status", None)
        if old_status and old_status != instance.status:
            _log("status_change", instance, details=f"{old_status} → {instance.status}")
        else:
            _log("update", instance)


@receiver(post_delete, sender=Case)
def case_deleted(sender, instance: Case, **kwargs):
    _log("delete", instance)


# ----------------------------
# AdminTask
# ----------------------------
@receiver(post_save, sender=AdminTask)
def task_saved(sender, instance: AdminTask, created, **kwargs):
    _log("create" if created else "update", instance)


@receiver(post_delete, sender=AdminTask)
def task_deleted(sender, instance: AdminTask, **kwargs):
    _log("delete", instance)


# ----------------------------
# StudentProfile
# ----------------------------
@receiver(post_save, sender=StudentProfile)
def profile_saved(sender, instance: StudentProfile, created, **kwargs):
    _log("create" if created else "update", instance)


@receiver(post_delete, sender=StudentProfile)
def profile_deleted(sender, instance: StudentProfile, **kwargs):
    _log("delete", instance)


# ----------------------------
# CaseResponse
# ----------------------------
@receiver(post_save, sender=CaseResponse)
def response_saved(sender, instance: CaseResponse, created, **kwargs):
    if created:
        _log("create", instance, details="Response added")
    else:
        _log("update", instance, details="Response edited")


@receiver(post_delete, sender=CaseResponse)
def response_deleted(sender, instance: CaseResponse, **kwargs):
    _log("delete", instance, details="Response deleted")
