from django.db import migrations


YU_HUA_COVERS = {
    136: "book_covers/yuhua-在细雨中呼喊.jpg",
    137: "book_covers/yuhua-活着.jpg",
    138: "book_covers/yuhua-许三观卖血记.jpg",
    142: "book_covers/yuhua-兄弟.jpg",
    144: "book_covers/yuhua-第七天.jpg",
    145: "book_covers/yuhua-我们生活在巨大的差距里.jpg",
    146: "book_covers/yuhua-文城.jpg",
    147: "book_covers/yuhua-山谷微风.jpg",
}


def attach_yuhua_covers(apps, schema_editor):
    Book = apps.get_model("books", "Book")
    for book_id, cover_path in YU_HUA_COVERS.items():
        Book.objects.filter(pk=book_id).update(cover_image=cover_path)


class Migration(migrations.Migration):
    dependencies = [("books", "0009_douban_book_covers")]

    operations = [migrations.RunPython(attach_yuhua_covers, migrations.RunPython.noop)]
