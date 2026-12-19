from django.urls import path
from . import views

app_name = 'books'

urlpatterns = [
    path('', views.book_list, name='book_list'),
    path('<int:book_id>/', views.book_detail, name='book_detail'),
    
    # Phase 6 - Book Management
    path('manage/', views.manage_books, name='manage_books'),
    path('manage/bulk/', views.bulk_books, name='bulk_books'),
    path('manage/trash/', views.book_trash, name='book_trash'),
    path('manage/trash/purge/', views.purge_books, name='purge_books'),
    path('manage/trash/<uuid:batch>/undo/', views.undo_book_deletion, name='undo_book_deletion'),
    path('add/', views.add_book, name='add_book'),
    path('import/', views.import_books, name='import_books'),
    path('import/covers/', views.import_covers, name='import_covers'),
    path('import/template.csv', views.download_import_csv, name='download_import_csv'),
    path('<int:book_id>/edit/', views.edit_book, name='edit_book'),
    path('<int:book_id>/cover/', views.cover_status, name='cover_status'),
    path('<int:book_id>/delete/', views.delete_book, name='delete_book'),
    path('<int:book_id>/copies/', views.manage_copies, name='manage_copies'),
    # Authors
path('authors/', views.manage_authors, name='manage_authors'),
path('authors/add/', views.add_author, name='add_author'),
path('authors/<int:author_id>/edit/', views.edit_author, name='edit_author'),
path('authors/<int:author_id>/delete/', views.delete_author, name='delete_author'),

# Categories
path('categories/', views.manage_categories, name='manage_categories'),
path('categories/add/', views.add_category, name='add_category'),
path('categories/bulk/add/', views.bulk_add_categories, name='bulk_add_categories'),
path('categories/bulk/delete/', views.bulk_delete_categories, name='bulk_delete_categories'),
path('categories/trash/', views.category_trash, name='category_trash'),
path('categories/trash/purge/', views.purge_categories, name='purge_categories'),
path('categories/trash/<uuid:batch>/undo/', views.undo_category_deletion, name='undo_category_deletion'),
path('categories/<int:category_id>/edit/', views.edit_category, name='edit_category'),
path('categories/<int:category_id>/delete/', views.delete_category, name='delete_category'),

# Publishers
path('publishers/', views.manage_publishers, name='manage_publishers'),
path('publishers/add/', views.add_publisher, name='add_publisher'),
path('publishers/<int:publisher_id>/edit/', views.edit_publisher, name='edit_publisher'),
path('publishers/<int:publisher_id>/delete/', views.delete_publisher, name='delete_publisher'),

# Digital Resources
path('<int:book_id>/digital/', views.manage_digital_resources, name='manage_digital'),
path('<int:book_id>/digital/upload/', views.upload_digital_resource, name='upload_digital'),
path('digital/<int:resource_id>/delete/', views.delete_digital_resource, name='delete_digital'),
path('digital/<int:resource_id>/download/', views.download_digital_resource, name='download_digital'),

# Reviews
path('<int:book_id>/review/', views.add_review, name='add_review'),
path('review/<int:review_id>/delete/', views.delete_review, name='delete_review'),

path('live-search/', views.live_search_books, name='live_search'),
]  
