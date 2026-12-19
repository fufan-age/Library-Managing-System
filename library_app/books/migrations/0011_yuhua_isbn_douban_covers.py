from django.db import migrations


YU_HUA_COVERS = {
    "《十八岁出门远行》": "book_covers/9787559484550.jpg",
    "《现实一种》": "book_covers/9787506343114.jpg",
    "《世事如烟》": "book_covers/9787506343138.jpg",
    "《鲜血梅花》": "book_covers/9787506365321.jpg",
    "《战栗》": "book_covers/9787506365307.jpg",
    "《我胆小如鼠》": "book_covers/9787559484543.jpg",
    "《黄昏里的男孩》": "book_covers/9787506365345.jpg",
}


def attach_yuhua_isbn_covers(apps, schema_editor):
    Book = apps.get_model("books", "Book")
    for title, cover_path in YU_HUA_COVERS.items():
        Book.objects.filter(title=title).update(cover_image=cover_path)


class Migration(migrations.Migration):
    dependencies = [("books", "0010_yuhua_douban_covers")]

    operations = [migrations.RunPython(attach_yuhua_isbn_covers, migrations.RunPython.noop)]
