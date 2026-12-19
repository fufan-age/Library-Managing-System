from django.contrib import admin
from django.utils import timezone

from circulation.reservations import reconcile_queue
from .catalog_stock import sync_copy_counts
from .models import Author, Publisher, Category, Book, BookCopy, DigitalResource, BookReview

@admin.register(Author)
class AuthorAdmin(admin.ModelAdmin):
    list_display = ('author_name', 'country', 'portrait_image')
    search_fields = ('author_name', 'biography')

@admin.register(Publisher)
class PublisherAdmin(admin.ModelAdmin):
    list_display = ('publisher_name', 'email', 'phone')
    search_fields = ('publisher_name',)

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('category_name', 'description_limit')
    search_fields = ('category_name',)

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ('title', 'isbn', 'author', 'category', 'available_copies', 'publication_year')
    list_filter = ('category', 'language', 'publication_year')
    search_fields = ('title', 'isbn', 'author__author_name')
    readonly_fields = ('total_copies', 'available_copies', 'average_rating')

    def has_delete_permission(self, request, obj=None):
        # Catalog deletions run through the staff recycle bin.
        return False

@admin.register(BookCopy)
class BookCopyAdmin(admin.ModelAdmin):
    list_display = ('barcode', 'book', 'status')
    list_filter = ('status',)
    search_fields = ('barcode', 'book__title')

    def get_queryset(self, request):
        return super().get_queryset(request).filter(book__deleted_at__isnull=True)

    def get_readonly_fields(self, request, obj=None):
        if obj is None:
            return ()
        if obj.status == "Issued" or obj.reservations.filter(status="Ready").exists():
            return ("book", "status")
        return ("book",)

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "status":
            kwargs["choices"] = [choice for choice in db_field.choices if choice[0] in ("Available", "Lost", "Damaged")]
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        reconcile_queue(obj.book, timezone.now())
        sync_copy_counts(obj.book)

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(DigitalResource)
class DigitalResourceAdmin(admin.ModelAdmin):
    list_display = ('book', 'file_type', 'access_level', 'download_count', 'uploaded_at')
    list_filter = ('access_level', 'file_type')
    search_fields = ('book__title',)

@admin.register(BookReview)
class BookReviewAdmin(admin.ModelAdmin):
    list_display = ('book', 'user', 'rating', 'created_at')
    list_filter = ('rating',)
    search_fields = ('book__title', 'user__username', 'comment')
