from django.contrib import admin
from .models import Fine, LibraryPolicy, Loan, Reservation


@admin.register(LibraryPolicy)
class LibraryPolicyAdmin(admin.ModelAdmin):
    list_display = ("default_loan_days",)
    fields = ("default_loan_days",)

    def has_add_permission(self, request):
        return not LibraryPolicy.objects.filter(pk=1).exists()

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(Loan)
class LoanAdmin(admin.ModelAdmin):
    list_display = ('user', 'copy', 'loan_date', 'due_date', 'status', 'fine_amount')
    list_filter = ('status', 'loan_date', 'due_date')
    search_fields = ('user__username', 'copy__book__title')
    readonly_fields = ('user', 'copy', 'loan_date', 'return_date', 'status', 'fine_amount')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ('user', 'book', 'reservation_date', 'expiry_date', 'status', 'held_copy', 'pickup_deadline')
    list_filter = ('status',)
    search_fields = ('user__username', 'book__title')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(Fine)
class FineAdmin(admin.ModelAdmin):
    list_display = ('user', 'amount', 'status', 'fine_date', 'paid_amount')
    list_filter = ('status',)
    search_fields = ('user__username',)
