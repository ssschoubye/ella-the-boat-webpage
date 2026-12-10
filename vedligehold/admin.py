from django.contrib import admin
from django.utils import timezone

from .models import STATUS_FAERDIG, Comment, Ticket


class CommentInline(admin.TabularInline):
    model = Comment
    extra = 0


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("title", "status", "created_by", "deadline", "archived", "updated_at")
    list_filter = ("status", "archived", "created_by", "assignees")
    filter_horizontal = ("assignees",)
    search_fields = ("title", "description")
    inlines = [CommentInline]

    def save_model(self, request, obj, form, change):
        """Keep the board's rules for tickets made or moved here: a new ticket,
        or one given another status, goes on top of its column, and
        completed_at follows the status as it does on the site."""
        if not change:
            if obj.status == STATUS_FAERDIG and obj.completed_at is None:
                obj.completed_at = timezone.now()
            obj.place_first()
        elif "status" in form.changed_data:
            # The form has already written the new status; put the old one
            # back so set_status() sees the change.
            new_status, obj.status = obj.status, form.initial["status"]
            obj.set_status(new_status)
        super().save_model(request, obj, form, change)
