# core/utils.py
from .models import AuditLog

def log_audit(user, action, obj=None, object_label="", details=""):
    object_type = ""
    object_id = ""

    if obj is not None:
        object_type = obj.__class__.__name__
        object_id = str(getattr(obj, "id", ""))
        if not object_label:
            object_label = str(obj)

    AuditLog.objects.create(
        user=user if getattr(user, "is_authenticated", False) else None,
        action=action,
        object_type=object_type,
        object_id=object_id,
        object_label=object_label or object_type,
        details=details or "",
    )
