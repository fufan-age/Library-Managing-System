from uuid import uuid4

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, Avg, Count
from django.http import JsonResponse, FileResponse, Http404, HttpResponse
from django.views.decorators.http import require_POST
from django.utils import timezone
from users.decorators import role_required
from community.models import CommunityPost
from .models import CATEGORY_NAME_MAX_LENGTH, Book, Author, Category, Publisher, BookCopy, DigitalResource, BookReview
from circulation.models import LibraryPolicy, Reservation
from circulation.reservations import refresh_reservations
from circulation.services import CirculationService
from django.core.paginator import Paginator
from circulation.models import Loan
from .catalog_stock import add_missing_copies, adjust_copies
from .forms import AuthorForm, BookForm, BulkCategoryForm, CatalogImportForm, CategoryForm, CopyAdjustmentForm, CoverImportForm, PublisherForm
from .import_service import import_catalog_csv

# ==================== READER SIDE ====================


def book_list(request):
    books = Book.objects.all().select_related('author', 'category').order_by('title')
    categories = Category.objects.all()

    query = request.GET.get('q', '')
    category_id = request.GET.get('category', '')

    if query:
        books = books.filter(
            Q(title__icontains=query) |
            Q(author__author_name__icontains=query) |
            Q(isbn__icontains=query)
        )

    if category_id.isascii() and category_id.isdecimal() and len(category_id) <= 18:
        books = books.filter(category_id=category_id, category__deleted_at__isnull=True)

    # Pagination - 8 books per page
    paginator = Paginator(books, 8)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'books': page_obj,
        'page_obj': page_obj,
        'categories': categories,
        'query': query,
        'selected_category': category_id,
    }
    return render(request, 'books/book_list.html', context)


def book_detail(request, book_id):
    refresh_reservations([book_id])
    book = get_object_or_404(Book, id=book_id)
    available_copies = book.copies.filter(status='Available')
    reservations = (
        request.user.reservations.filter(book=book).order_by("-pk")
        if request.user.is_authenticated and request.user.is_reader()
        else Reservation.objects.none()
    )
    my_reservation = reservations.filter(status__in=Reservation.ACTIVE_STATUSES).first()

    reviews = book.reviews.select_related('user').order_by('-created_at')
    my_review = reviews.filter(user=request.user).first() if request.user.is_authenticated else None

    related_books = Book.objects.filter(
        category_id=book.category_id
    ).exclude(id=book.id).select_related('author')[:4] if book.active_category else []

    digital_resources = book.digital_resources.all()

    context = {
        'book': book,
        'available_copies': available_copies,
        'borrow_days': LibraryPolicy.get_solo().default_loan_days,
        'my_review': my_review,
        'reviews': reviews,
        'related_books': related_books,
        'digital_resources': digital_resources,
        'my_reservation': my_reservation,
        'latest_reservation': reservations.first() if my_reservation is None else None,
    }
    return render(request, 'books/book_detail.html', context)


def _update_average_rating(book):
    avg = book.reviews.aggregate(avg=Avg('rating'))['avg']
    book.average_rating = round(avg, 2) if avg is not None else 0.00
    book.save(update_fields=['average_rating'])


@login_required
@role_required('Reader')
@require_POST
def add_review(request, book_id):
    book = get_object_or_404(Book, id=book_id)

    try:
        rating = int(request.POST.get('rating', ''))
        if rating < 1 or rating > 5:
            raise ValueError
    except (TypeError, ValueError):
        messages.error(request, "Please choose a rating between 1 and 5 stars.")
        return redirect('books:book_detail', book_id=book.id)

    comment = request.POST.get('comment', '').strip()

    review, created = BookReview.objects.update_or_create(
        book=book, user=request.user,
        defaults={'rating': rating, 'comment': comment}
    )
    _update_average_rating(book)

    messages.success(request, "Thanks for your review!" if created else "Your review was updated.")
    return redirect('books:book_detail', book_id=book.id)


@login_required
@role_required('Reader')
@require_POST
def delete_review(request, review_id):
    review = get_object_or_404(BookReview, id=review_id)
    book = review.book
    review.delete()
    _update_average_rating(book)
    messages.success(request, "评价已删除。")
    return redirect('books:book_detail', book_id=book.id)


@login_required
def download_digital_resource(request, resource_id):
    resource = get_object_or_404(DigitalResource, id=resource_id)

    if not resource.file:
        raise Http404("This resource has no file attached.")

    resource.download_count += 1
    resource.save(update_fields=['download_count'])

    return FileResponse(
        resource.file.open('rb'),
        as_attachment=True,
        filename=resource.file.name.rsplit('/', 1)[-1],
    )


# ==================== PHASE 6: BOOK MANAGEMENT (Staff) ====================
@login_required
@role_required('Admin', 'Librarian')
def manage_books(request):
    books = Book.objects.select_related('author', 'category', 'publisher').annotate(
        copy_total=Count('copies', distinct=True),
        available_count=Count('copies', filter=Q(copies__status='Available'), distinct=True),
        issued_count=Count('copies', filter=Q(copies__status='Issued'), distinct=True),
        reserved_count=Count('copies', filter=Q(copies__status='Reserved'), distinct=True),
    )

    query = request.GET.get('q', '')
    category_id = request.GET.get('category', '')

    if query:
        books = books.filter(
            Q(title__icontains=query) |
            Q(isbn__icontains=query) |
            Q(author__author_name__icontains=query)
        )

    if category_id.isascii() and category_id.isdecimal() and len(category_id) <= 18:
        books = books.filter(category_id=category_id, category__deleted_at__isnull=True)

    categories = Category.objects.all()

    undo_batch = request.session.get('catalog_undo_batch')
    if undo_batch and not _trashed_books().filter(deletion_batch=undo_batch).exists():
        request.session.pop('catalog_undo_batch', None)
        undo_batch = None
    context = {
        'books': books,
        'categories': categories,
        'query': query,
        'selected_category': category_id,
        'undo_batch': undo_batch,
    }
    return render(request, 'books/manage_books_v2.html', context)


@login_required
@role_required('Admin', 'Librarian')
def add_book(request):
    form = BookForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            book = form.save(commit=False)
            count = form.cleaned_data['total_copies']
            book.total_copies = 0
            book.available_copies = 0
            book.save()
            add_missing_copies(book, count)
        messages.success(request, f'《{book.title}》已入库，共生成 {count} 册馆藏副本。')
        return redirect('books:manage_books')

    return render(request, 'books/catalog_form.html', {
        'form': form,
        'page_title': '新增图书',
        'submit_label': '保存图书并生成副本',
        'is_create': True,
    })


@login_required
@role_required('Admin', 'Librarian')
@transaction.atomic
def edit_book(request, book_id):
    books = Book.objects.select_for_update() if request.method == 'POST' else Book.objects
    book = get_object_or_404(books, id=book_id)
    form = BookForm(request.POST or None, request.FILES or None, instance=book)
    form.fields['total_copies'].initial = book.copies.count()
    form.fields['total_copies'].disabled = True
    form.fields['total_copies'].help_text = '册数请在“副本管理”中调整，避免影响正在借出的图书。'
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'《{book.title}》的书目信息已更新。')
        return redirect('books:manage_books')
    return render(request, 'books/catalog_form.html', {
        'book': book,
        'form': form,
        'page_title': '编辑书目信息',
        'submit_label': '保存修改',
        'is_create': False,
    })


@login_required
@role_required('Admin', 'Librarian')
def cover_status(request, book_id):
    book = get_object_or_404(Book.objects.select_related('author'), pk=book_id)
    has_cover = bool(
        book.cover_image
        and book.cover_image.name
        and book.cover_image.storage.exists(book.cover_image.name)
    )
    return render(request, 'books/cover_status.html', {
        'book': book,
        'has_cover': has_cover,
    })


def _book_has_protected_records(book):
    return (
        Loan.objects.filter(copy__book=book).exists()
        or Reservation.objects.filter(book=book).exists()
        or BookReview.objects.filter(book=book).exists()
        or CommunityPost.objects.filter(book=book).exists()
        or DigitalResource.objects.filter(book=book).exists()
        or book.copies.filter(status__in=('Issued', 'Reserved')).exists()
    )


def _trash_catalog_book(book, batch):
    if _book_has_protected_records(book):
        raise ValidationError('已有借阅、预约、评论或数字资源记录，不能移入回收站。')
    book.deleted_at = timezone.now()
    book.deletion_batch = batch
    book.save(update_fields=('deleted_at', 'deletion_batch'))


@login_required
@role_required('Admin', 'Librarian')
def delete_book(request, book_id):
    book = get_object_or_404(Book, id=book_id)
    if request.method == 'POST':
        title = book.title
        batch = uuid4()
        try:
            with transaction.atomic():
                _trash_catalog_book(Book.objects.select_for_update().get(pk=book_id), batch)
        except ValidationError as exc:
            messages.error(request, exc.message)
        except (Book.DoesNotExist, IntegrityError):
            messages.error(request, '书目已变更，请刷新后重试。')
        else:
            request.session['catalog_undo_batch'] = str(batch)
            messages.success(request, f'《{title}》已移入回收站。')
        return redirect('books:manage_books')

    return render(request, 'books/delete_book.html', {'book': book})


def _selected_ids(request):
    raw = request.POST.getlist('selected_ids')
    if not raw or any(not value.isascii() or not value.isdecimal() or len(value) > 18 for value in raw):
        raise ValidationError('请勾选要处理的有效记录。')
    return sorted({int(value) for value in raw})


@login_required
@role_required('Admin', 'Librarian')
@require_POST
def bulk_books(request):
    action = request.POST.get('action')
    quantity = None
    batch = uuid4() if action == 'delete' else None
    try:
        selected = _selected_ids(request)
        if action != 'delete':
            form = CopyAdjustmentForm(request.POST)
            if not form.is_valid():
                raise ValidationError('请选择副本操作，并填写每种图书要调整的册数（1 至 500）。')
            quantity = form.cleaned_data['quantity']
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect('books:manage_books')

    succeeded = changed_copies = 0
    failures = []
    for book_id in selected:
        label = f'书目编号 {book_id}'
        try:
            with transaction.atomic():
                book = Book.objects.select_for_update().get(pk=book_id)
                label = f'《{book.title}》'
                if action == 'delete':
                    _trash_catalog_book(book, batch)
                    changed = 0
                else:
                    changed = adjust_copies(book, action, quantity)
        except Book.DoesNotExist:
            failures.append(f'{label}已不存在')
        except ValidationError as exc:
            failures.append(f'{label}{exc.message}')
        except IntegrityError:
            failures.append(f'{label}的数据已变更，请刷新后重试')
        else:
            succeeded += 1
            changed_copies += changed
    if succeeded:
        if action == 'delete':
            request.session['catalog_undo_batch'] = str(batch)
            messages.success(request, f'已将 {succeeded} 种书目移入回收站。')
        else:
            messages.success(request, f'已处理 {succeeded} 种图书，共调整 {changed_copies} 册副本。')
    if failures:
        messages.warning(request, f'{len(failures)} 项未处理。' + ' '.join(failures[:5]))
    return redirect('books:manage_books')


def _trashed_books():
    return Book.all_objects.filter(deleted_at__isnull=False)


def _restore_books(request, books):
    count = books.update(deleted_at=None, deletion_batch=None)
    if count:
        messages.success(request, f'已恢复 {count} 种书目。')
    else:
        messages.info(request, '所选书目已恢复，或回收站中没有这些书目。')


@login_required
@role_required('Admin', 'Librarian')
def book_trash(request):
    if request.method == 'POST':
        try:
            selected = _selected_ids(request)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            _restore_books(request, _trashed_books().filter(pk__in=selected))
        return redirect('books:book_trash')

    books = _trashed_books().order_by('-deleted_at', 'pk')
    return render(request, 'books/catalog_trash.html', {
        'items': books, 'kind': '书目', 'unit': '种',
        'description': '恢复书目时，馆藏副本会一并恢复。',
        'list_url': 'books:manage_books', 'list_name': '图书目录', 'purge_url': 'books:purge_books',
    })


@login_required
@role_required('Admin', 'Librarian')
@require_POST
def purge_books(request):
    try:
        selected = _selected_ids(request)
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect('books:book_trash')

    books = _trashed_books().filter(pk__in=selected)
    if request.POST.get('confirm') != 'purge':
        if not books.exists():
            messages.info(request, '回收站中没有所选书目。')
            return redirect('books:book_trash')
        return render(request, 'books/confirm_catalog_purge.html', {
            'items': books, 'kind': '书目', 'unit': '种',
            'warning': '书目和馆藏副本将一起删除，操作无法撤销。',
            'trash_url': 'books:book_trash', 'purge_url': 'books:purge_books',
        })

    deleted = 0
    skipped = []
    for book_id in selected:
        try:
            with transaction.atomic():
                book = books.select_for_update().get(pk=book_id)
                if _book_has_protected_records(book):
                    skipped.append(f'《{book.title}》有关联记录')
                    continue
                book.delete()
        except Book.DoesNotExist:
            skipped.append(f'书目编号 {book_id} 已不在回收站')
        except IntegrityError:
            skipped.append(f'书目编号 {book_id} 的数据已变更')
        else:
            deleted += 1

    if deleted:
        messages.success(request, f'已彻底删除 {deleted} 种书目及其馆藏副本。')
    if skipped:
        messages.warning(request, f'{len(skipped)} 项未删除。' + '。'.join(skipped[:5]) + '。')
    return redirect('books:book_trash')


@login_required
@role_required('Admin', 'Librarian')
@require_POST
def undo_book_deletion(request, batch):
    _restore_books(request, _trashed_books().filter(deletion_batch=batch))
    return redirect('books:manage_books')


@login_required
@role_required('Admin', 'Librarian')
def manage_copies(request, book_id):
    refresh_reservations([book_id])
    book = get_object_or_404(Book, id=book_id)
    form = CopyAdjustmentForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        quantity = form.cleaned_data['quantity']
        action = form.cleaned_data['action']
        try:
            with transaction.atomic():
                book = Book.objects.select_for_update().get(pk=book_id)
                adjust_copies(book, action, quantity)
        except ValidationError as exc:
            form.add_error('quantity', exc.message)
        else:
            verb = '增加' if action == 'add' else '下架'
            messages.success(request, f'已为《{book.title}》{verb} {quantity} 册副本。')
            return redirect('books:manage_copies', book_id=book.id)

    copies = book.copies.order_by('barcode')
    return render(request, 'books/manage_copies.html', {
        'book': book,
        'copies': copies,
        'form': form,
        'copy_counts': {
            'total': book.copies.count(),
            'available': book.copies.filter(status='Available').count(),
            'issued': book.copies.filter(status='Issued').count(),
            'reserved': book.copies.filter(status='Reserved').count(),
        },
    })


@login_required
@role_required('Admin', 'Librarian')
def import_books(request):
    form = CatalogImportForm(
        request.POST if request.method == 'POST' else None,
        request.FILES if request.method == 'POST' else None,
    )
    report = None
    if request.method == 'POST' and form.is_valid():
        try:
            report = import_catalog_csv(form.cleaned_data['file'])
        except ValueError as exc:
            form.add_error('file', str(exc))
    return render(request, 'books/import_books.html', {'form': form, 'report': report})


@login_required
@role_required('Admin', 'Librarian')
def download_import_csv(request):
    response = HttpResponse(
        'isbn,title,author,category,publisher,publication_year,language,edition,shelf_location,summary,copies\\n',
        content_type='text/csv; charset=utf-8',
    )
    response['Content-Disposition'] = 'attachment; filename="book_import_template.csv"'
    return response


@login_required
@role_required('Admin', 'Librarian')
def import_covers(request):
    form = CoverImportForm(request.POST or None, request.FILES or None)
    report = None
    if request.method == 'POST' and form.is_valid():
        report = {'updated': 0, 'skipped': 0, 'errors': []}
        for uploaded in form.cleaned_data['files']:
            stem = uploaded.name.rsplit('.', 1)[0].strip()
            book = Book.objects.filter(isbn=stem).first()
            if book is None:
                report['skipped'] += 1
                report['errors'].append(f"{uploaded.name}：找不到 ISBN 或馆藏编号为“{stem}”的书目。")
                continue
            if book.cover_image and not form.cleaned_data['replace_existing']:
                report['skipped'] += 1
                report['errors'].append(f"{uploaded.name}： 《{book.title}》已有封面，未覆盖。")
                continue
            extension = uploaded.name.rsplit('.', 1)[-1].lower()
            target_name = f"book_covers/{stem}.{extension}"
            if book.cover_image.storage.exists(target_name):
                book.cover_image.storage.delete(target_name)
            book.cover_image.save(f"{stem}.{extension}", uploaded, save=True)
            report['updated'] += 1
        if report['updated']:
            messages.success(request, f"已为 {report['updated']} 本图书保存本地封面。")
    return render(request, 'books/import_covers.html', {'form': form, 'report': report})


# ==================== MANAGE AUTHORS ====================
def _reference_form(request, form_class, instance, title, list_url, success_text):
    form = form_class(request.POST or None, request.FILES or None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, success_text)
        return redirect(list_url)
    return render(request, 'books/reference_form.html', {
        'form': form,
        'page_title': title,
        'list_url': list_url,
        'category_example': CategoryForm.example_description if form_class is CategoryForm else '',
    })


@login_required
@role_required('Admin', 'Librarian')
def manage_authors(request):
    authors = Author.objects.all().order_by('author_name')
    query = request.GET.get('q', '')
    if query:
        authors = authors.filter(author_name__icontains=query)
    return render(request, 'books/manage_authors.html', {'authors': authors, 'query': query})


@login_required
@role_required('Admin', 'Librarian')
def add_author(request):
    return _reference_form(request, AuthorForm, None, '新增作者', 'books:manage_authors', '作者已保存。')


@login_required
@role_required('Admin', 'Librarian')
def edit_author(request, author_id):
    author = get_object_or_404(Author, id=author_id)
    return _reference_form(request, AuthorForm, author, '编辑作者', 'books:manage_authors', '作者信息已更新。')


@login_required
@role_required('Admin', 'Librarian')
def delete_author(request, author_id):
    author = get_object_or_404(Author, id=author_id)
    if request.method == 'POST':
        author.delete()
        messages.success(request, "Author deleted successfully!")
        return redirect('books:manage_authors')
    return render(request, 'books/delete_author.html', {'author': author})


# ==================== MANAGE CATEGORIES ====================
@login_required
@role_required('Admin', 'Librarian')
def manage_categories(request):
    categories = Category.objects.all().order_by('category_name')
    undo_batch = request.session.get('category_undo_batch')
    if undo_batch and not _trashed_categories().filter(deletion_batch=undo_batch).exists():
        request.session.pop('category_undo_batch', None)
        undo_batch = None
    return render(request, 'books/manage_categories.html', {
        'categories': categories,
        'undo_batch': undo_batch,
    })


@login_required
@role_required('Admin', 'Librarian')
def bulk_add_categories(request):
    form = BulkCategoryForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        created = existing = trashed = 0
        with transaction.atomic():
            for name in form.cleaned_data['names']:
                category, was_created = Category.all_objects.get_or_create(category_name=name)
                if category.deleted_at:
                    trashed += 1
                elif was_created:
                    created += 1
                else:
                    existing += 1
        messages.success(request, f'新增 {created} 个分类，已有 {existing} 个。')
        if trashed:
            messages.warning(request, f'{trashed} 个同名分类在回收站，可从回收站恢复。')
        return redirect('books:manage_categories')
    return render(request, 'books/reference_form.html', {
        'form': form, 'page_title': '批量新增分类', 'list_url': 'books:manage_categories',
        'intro': f'每行填写一个分类名称，每批最多 100 个分类，每个名称最多 {CATEGORY_NAME_MAX_LENGTH} 个字符。',
    })


@login_required
@role_required('Admin', 'Librarian')
@require_POST
def bulk_delete_categories(request):
    try:
        selected = _selected_ids(request)
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect('books:manage_categories')

    _trash_categories(request, Category.objects.filter(pk__in=selected))
    return redirect('books:manage_categories')


def _trash_categories(request, categories):
    batch = uuid4()
    count = categories.update(deleted_at=timezone.now(), deletion_batch=batch)
    if count:
        request.session['category_undo_batch'] = str(batch)
        messages.success(request, f'已将 {count} 个分类移入回收站。')
    else:
        messages.info(request, '所选分类已不在分类列表中。')


def _trashed_categories():
    return Category.all_objects.filter(deleted_at__isnull=False)


def _restore_categories(request, categories):
    count = categories.update(deleted_at=None, deletion_batch=None)
    if count:
        messages.success(request, f'已恢复 {count} 个分类。')
    else:
        messages.info(request, '所选分类已不在回收站。')


@login_required
@role_required('Admin', 'Librarian')
def category_trash(request):
    categories = _trashed_categories().order_by('-deleted_at', 'pk')
    if request.method == 'POST':
        try:
            selected = _selected_ids(request)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            _restore_categories(request, categories.filter(pk__in=selected))
        return redirect('books:category_trash')
    return render(request, 'books/catalog_trash.html', {
        'items': categories, 'kind': '分类', 'unit': '个',
        'description': '恢复分类时，仍与该分类关联的图书会重新显示原分类。',
        'list_url': 'books:manage_categories', 'list_name': '分类管理', 'purge_url': 'books:purge_categories',
    })


@login_required
@role_required('Admin', 'Librarian')
@require_POST
def undo_category_deletion(request, batch):
    _restore_categories(request, _trashed_categories().filter(deletion_batch=batch))
    return redirect('books:manage_categories')


@login_required
@role_required('Admin', 'Librarian')
@require_POST
def purge_categories(request):
    try:
        selected = _selected_ids(request)
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect('books:category_trash')

    categories = _trashed_categories().filter(pk__in=selected)
    if request.POST.get('confirm') != 'purge':
        if not categories.exists():
            messages.info(request, '回收站中没有所选分类。')
            return redirect('books:category_trash')
        return render(request, 'books/confirm_catalog_purge.html', {
            'items': categories, 'kind': '分类', 'unit': '个',
            'warning': '彻底删除后，关联图书会归为未分类，分类无法撤销或恢复。',
            'trash_url': 'books:category_trash', 'purge_url': 'books:purge_categories',
        })

    with transaction.atomic():
        locked_ids = list(categories.select_for_update().order_by('pk').values_list('pk', flat=True))
        _, deleted = categories.filter(pk__in=locked_ids).delete()
    count = deleted.get(Category._meta.label, 0)
    if count:
        messages.success(request, f'已彻底删除 {count} 个分类，关联图书已归为未分类。')
    if count < len(selected):
        messages.info(request, f'{len(selected) - count} 个分类已不在回收站。')
    return redirect('books:category_trash')


@login_required
@role_required('Admin', 'Librarian')
def add_category(request):
    return _reference_form(request, CategoryForm, None, '新增分类', 'books:manage_categories', '分类已保存。')


@login_required
@role_required('Admin', 'Librarian')
@transaction.atomic
def edit_category(request, category_id):
    categories = Category.objects.select_for_update() if request.method == 'POST' else Category.objects
    category = get_object_or_404(categories, id=category_id)
    return _reference_form(request, CategoryForm, category, '编辑分类', 'books:manage_categories', '分类信息已更新。')


@login_required
@role_required('Admin', 'Librarian')
def delete_category(request, category_id):
    if request.method == 'POST':
        _trash_categories(request, Category.objects.filter(pk=category_id))
        return redirect('books:manage_categories')
    category = get_object_or_404(Category, id=category_id)
    return render(request, 'books/delete_category.html', {'category': category})


# ==================== MANAGE PUBLISHERS ====================
@login_required
@role_required('Admin', 'Librarian')
def manage_publishers(request):
    publishers = Publisher.objects.all().order_by('publisher_name')
    return render(request, 'books/manage_publishers.html', {'publishers': publishers})


@login_required
@role_required('Admin', 'Librarian')
def add_publisher(request):
    return _reference_form(request, PublisherForm, None, '新增出版社', 'books:manage_publishers', '出版社已保存。')


@login_required
@role_required('Admin', 'Librarian')
def edit_publisher(request, publisher_id):
    publisher = get_object_or_404(Publisher, id=publisher_id)
    return _reference_form(request, PublisherForm, publisher, '编辑出版社', 'books:manage_publishers', '出版社信息已更新。')


@login_required
@role_required('Admin', 'Librarian')
def delete_publisher(request, publisher_id):
    publisher = get_object_or_404(Publisher, id=publisher_id)
    if request.method == 'POST':
        publisher.delete()
        messages.success(request, "Publisher deleted successfully!")
        return redirect('books:manage_publishers')
    return render(request, 'books/delete_publisher.html', {'publisher': publisher})

# ==================== DIGITAL RESOURCES (PDF / Journal) ====================

@login_required
@role_required('Admin', 'Librarian')
def manage_digital_resources(request, book_id):
    book = get_object_or_404(Book, id=book_id)
    resources = DigitalResource.objects.filter(book=book)
    return render(request, 'books/manage_digital.html', {
        'book': book,
        'resources': resources
    })


@login_required
@role_required('Admin', 'Librarian')
def upload_digital_resource(request, book_id):
    book = get_object_or_404(Book, id=book_id)

    if request.method == 'POST':
        file = request.FILES.get('file')
        file_type = request.POST.get('file_type', 'pdf')
        access_level = request.POST.get('access_level', 'Member')

        if file:
            DigitalResource.objects.create(
                book=book,
                file=file,
                file_type=file_type,
                access_level=access_level
            )
            messages.success(request, "Digital resource uploaded successfully!")
            return redirect('books:manage_digital', book_id=book.id)
        else:
            messages.error(request, "Please select a file to upload.")

    return render(request, 'books/upload_digital.html', {'book': book})


@login_required
@role_required('Admin', 'Librarian')
def delete_digital_resource(request, resource_id):
    resource = get_object_or_404(DigitalResource, id=resource_id)
    book_id = resource.book.id

    if request.method == 'POST':
        resource.delete()
        messages.success(request, "Digital resource deleted successfully!")
        return redirect('books:manage_digital', book_id=book_id)

    return render(request, 'books/delete_digital.html', {'resource': resource})


def live_search_books(request):
    query = request.GET.get('q', '').strip()
    category_id = request.GET.get('category', '')
    sort_by = request.GET.get('sort', 'title')  # default sort

    books = Book.objects.select_related('author', 'category').all()

    if query:
        books = books.filter(
            Q(title__icontains=query) |
            Q(author__author_name__icontains=query) |
            Q(isbn__icontains=query)
        )

    if category_id.isascii() and category_id.isdecimal() and len(category_id) <= 18:
        books = books.filter(category_id=category_id, category__deleted_at__isnull=True)

    # Sorting
    if sort_by == 'title':
        books = books.order_by('title')
    elif sort_by == 'title_desc':
        books = books.order_by('-title')
    elif sort_by == 'available':
        books = books.order_by('-available_copies')
    elif sort_by == 'newest':
        books = books.order_by('-id')  # newest first
    else:
        books = books.order_by('title')

    results = []
    for book in books[:30]:
        category = book.active_category
        results.append({
            'id': book.id,
            'title': book.title,
            'author': book.author.author_name if book.author else 'Unknown',
            'category': category.category_name if category else '未分类',
            'available': book.available_copies,
            'cover_url': book.cover_image.url if book.cover_image else '',
            'url': f'/books/{book.id}/'
        })

    return JsonResponse({'books': results})
