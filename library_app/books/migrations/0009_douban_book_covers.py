from django.db import migrations


COVER_PATHS = {
    "9780156030083": "book_covers/9780156030083.jpg",
    "9780156837507": "book_covers/9780156837507.jpg",
    "9780330258647": "book_covers/9780330258647.jpg",
    "9780441172719": "book_covers/9780441172719.jpg",
    "9780441569595": "book_covers/9780441569595.jpg",
    "9780812550702": "book_covers/9780812550702.jpg",
    "9787229030933": "book_covers/9787229030933.jpg",
    "9787536692930": "book_covers/9787536692930.jpg",
    "9787536693968": "book_covers/9787536693968.jpg",
    "CAT-769152f1d8ae5aa4349a85aa": "book_covers/CAT-769152f1d8ae5aa4349a85aa.jpg",
    "CAT-5935c9625b1dc9fa792c2423": "book_covers/CAT-5935c9625b1dc9fa792c2423.jpg",
    "CAT-7d9da2ec1dd269ade7fe3dfe": "book_covers/CAT-7d9da2ec1dd269ade7fe3dfe.jpg",
    "CAT-40dd65595a5b923286765018": "book_covers/CAT-40dd65595a5b923286765018.jpg",
    "CAT-1972beaf2f11d88813cfd20d": "book_covers/CAT-1972beaf2f11d88813cfd20d.jpg",
    "CAT-3656a4d7702615ddd0214cd1": "book_covers/CAT-3656a4d7702615ddd0214cd1.jpg",
}


def attach_douban_covers(apps, schema_editor):
    Book = apps.get_model("books", "Book")
    for isbn, cover_path in COVER_PATHS.items():
        Book.objects.filter(isbn=isbn).update(cover_image=cover_path)


class Migration(migrations.Migration):
    dependencies = [("books", "0008_catalog_image_paths")]

    operations = [migrations.RunPython(attach_douban_covers, migrations.RunPython.noop)]
