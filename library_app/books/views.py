from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Q, Avg, Count
from django.http import JsonResponse, FileResponse, Http404, HttpResponse
from django.views.decorators.http import require_POST
from users.decorators import role_required
from community.models import CommunityPost
from .models import Book, Author, Category, Publisher, BookCopy, DigitalResource, BookReview
from circulation.models import Reservation
from django.core.paginator import Paginator
from circulation.models import Loan
from .forms import AuthorForm, BookForm, CatalogImportForm, CategoryForm, CopyAdjustmentForm, PublisherForm
from .import_service import _add_missing_copies, import_catalog_csv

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

    if category_id:
        books = books.filter(category_id=category_id)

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
    book = get_object_or_404(Book, id=book_id)
    available_copies = book.copies.filter(status='Available')
    my_reservation = (
        Reservation.objects.filter(user=request.user, book=book, status='Pending').first()
        if request.user.is_authenticated
        else None
    )

    reviews = book.reviews.select_related('user').order_by('-created_at')
    my_review = reviews.filter(user=request.user).first() if request.user.is_authenticated else None

    related_books = Book.objects.filter(
        category=book.category
    ).exclude(id=book.id).select_related('author')[:4] if book.category else []

    digital_resources = book.digital_resources.all()

    context = {
        'book': book,
        'available_copies': available_copies,
        'my_review': my_review,
        'reviews': reviews,
        'related_books': related_books,
        'digital_resources': digital_resources,
        'my_reservation': my_reservation,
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

    if category_id:
        books = books.filter(category_id=category_id)

    categories = Category.objects.all()

    context = {
        'books': books,
        'categories': categories,
        'query': query,
        'selected_category': category_id,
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
            _add_missing_copies(book, count)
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
def edit_book(request, book_id):
    book = get_object_or_404(Book, id=book_id)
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
def delete_book(request, book_id):
    book = get_object_or_404(Book, id=book_id)

    if request.method == 'POST':
        has_history = (
            Loan.objects.filter(copy__book=book).exists()
            or Reservation.objects.filter(book=book).exists()
            or BookReview.objects.filter(book=book).exists()
            or CommunityPost.objects.filter(book=book).exists()
            or DigitalResource.objects.filter(book=book).exists()
        )
        if has_history:
            messages.error(request, '该图书已有借阅、预约、评论或数字资源记录，不能删除。请保留书目以维护历史数据。')
            return redirect('books:manage_books')
        title = book.title
        book.delete()
        messages.success(request, f'《{title}》已删除。')
        return redirect('books:manage_books')

    return render(request, 'books/delete_book.html', {'book': book})


@login_required
@role_required('Admin', 'Librarian')
def manage_copies(request, book_id):
    book = get_object_or_404(Book, id=book_id)
    form = CopyAdjustmentForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        quantity = form.cleaned_data['quantity']
        action = form.cleaned_data['action']
        if action == 'add':
            if book.copies.count() + quantity > 500:
                form.add_error('quantity', '单本图书最多管理 500 册馆藏副本。')
            else:
                _add_missing_copies(book, book.copies.count() + quantity)
                messages.success(request, f'已为《{book.title}》增加 {quantity} 册副本。')
                return redirect('books:manage_copies', book_id=book.id)
        else:
            available_ids = list(
                book.copies.filter(status='Available').order_by('-id').values_list('id', flat=True)[:quantity]
            )
            if len(available_ids) < quantity:
                form.add_error('quantity', f'当前只有 {len(available_ids)} 册可借副本，不能下架 {quantity} 册。')
            else:
                BookCopy.objects.filter(id__in=available_ids).delete()
                book.total_copies = book.copies.count()
                book.available_copies = book.copies.filter(status='Available').count()
                book.save(update_fields=('total_copies', 'available_copies'))
                messages.success(request, f'已安全下架 {quantity} 册未借出的副本。')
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
    form = CatalogImportForm(request.POST or None, request.FILES or None)
    report = None
    if request.method == 'POST' and form.is_valid():
        try:
            report = import_catalog_csv(form.cleaned_data['file'])
        except ValueError as exc:
            form.add_error('file', str(exc))
        else:
            messages.success(request, f'导入处理完成：新增 {report.created} 本，更新 {report.updated} 本，新增副本 {report.copies_added} 册，跳过 {report.skipped} 行。')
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


# ==================== MANAGE AUTHORS ====================
def _reference_form(request, form_class, instance, title, list_url, success_text):
    form = form_class(request.POST or None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, success_text)
        return redirect(list_url)
    return render(request, 'books/reference_form.html', {
        'form': form,
        'page_title': title,
        'list_url': list_url,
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
    return render(request, 'books/manage_categories.html', {'categories': categories})


@login_required
@role_required('Admin', 'Librarian')
def add_category(request):
    return _reference_form(request, CategoryForm, None, '新增分类', 'books:manage_categories', '分类已保存。')


@login_required
@role_required('Admin', 'Librarian')
def edit_category(request, category_id):
    category = get_object_or_404(Category, id=category_id)
    return _reference_form(request, CategoryForm, category, '编辑分类', 'books:manage_categories', '分类信息已更新。')


@login_required
@role_required('Admin', 'Librarian')
def delete_category(request, category_id):
    category = get_object_or_404(Category, id=category_id)
    if request.method == 'POST':
        category.delete()
        messages.success(request, "Category deleted successfully!")
        return redirect('books:manage_categories')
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

    if category_id:
        books = books.filter(category_id=category_id)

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
        results.append({
            'id': book.id,
            'title': book.title,
            'author': book.author.author_name if book.author else 'Unknown',
            'category': book.category.category_name if book.category else 'General',
            'available': book.available_copies,
            'url': f'/books/{book.id}/'
        })

    return JsonResponse({'books': results})
