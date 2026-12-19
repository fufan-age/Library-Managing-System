from django.db import migrations


COVER_ISBNS = (
    "9780156030083",
    "9780156837507",
    "9780330258647",
    "9780441172719",
    "9780441569595",
    "9780812550702",
    "9787229030933",
    "9787536692930",
    "9787536693968",
)

AUTHOR_PORTRAITS = {
    "刘慈欣": "author_portraits/liu-cixin.jpg",
    "道格拉斯·亚当斯": "author_portraits/douglas-adams.jpg",
    "弗兰克·赫伯特": "author_portraits/frank-herbert.jpg",
    "威廉·吉布森": "author_portraits/william-gibson.jpg",
    "奥森·斯科特·卡德": "author_portraits/orson-scott-card.jpg",
    "斯坦尼斯瓦夫·莱姆": "author_portraits/stanislaw-lem.jpg",
    "丹尼尔·凯斯": "author_portraits/daniel-keyes.jpg",
}


def attach_catalog_images(apps, schema_editor):
    Book = apps.get_model("books", "Book")
    Author = apps.get_model("books", "Author")
    for isbn in COVER_ISBNS:
        Book.objects.filter(isbn=isbn).update(cover_image=f"book_covers/{isbn}.jpg")
    for name, path in AUTHOR_PORTRAITS.items():
        Author.objects.filter(author_name=name).update(portrait_image=path)


class Migration(migrations.Migration):
    dependencies = [("books", "0007_author_portrait_image")]

    operations = [migrations.RunPython(attach_catalog_images, migrations.RunPython.noop)]
