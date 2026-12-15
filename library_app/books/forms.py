from django import forms
from django.core.exceptions import ValidationError

from .models import Author, Book, Category, Publisher


class BookForm(forms.ModelForm):
    total_copies = forms.IntegerField(
        min_value=1,
        max_value=500,
        label="馆藏册数",
        help_text="首次建档时生成对应数量的馆藏副本，最多 500 册。",
    )

    class Meta:
        model = Book
        fields = (
            "title",
            "isbn",
            "author",
            "category",
            "publisher",
            "publication_year",
            "language",
            "edition",
            "shelf_location",
            "summary",
            "cover_image",
            "total_copies",
        )
        labels = {
            "title": "书名",
            "isbn": "ISBN 或馆藏编号",
            "author": "作者",
            "category": "分类",
            "publisher": "出版社",
            "publication_year": "出版年份",
            "language": "语言",
            "edition": "版次",
            "shelf_location": "书架位置",
            "summary": "内容简介",
            "cover_image": "封面图片",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            css_class = "form-select" if isinstance(field.widget, forms.Select) else "form-control"
            field.widget.attrs["class"] = f"{field.widget.attrs.get('class', '')} {css_class}".strip()
        self.fields["title"].required = True
        widgets = {
            "summary": forms.Textarea(attrs={"rows": 4}),
            "publication_year": forms.NumberInput(attrs={"min": 1, "max": 2200}),
            "language": forms.TextInput(attrs={"placeholder": "例如：中文"}),
        }

    def clean_isbn(self):
        isbn = self.cleaned_data.get("isbn", "").strip()
        return isbn or None

    def clean_publication_year(self):
        year = self.cleaned_data.get("publication_year")
        if year and year > 2200:
            raise ValidationError("出版年份不能晚于 2200 年。")
        return year


class CatalogImportForm(forms.Form):
    file = forms.FileField(label="选择 CSV 文件")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["file"].widget.attrs["class"] = "form-control"

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        if not uploaded.name.lower().endswith(".csv"):
            raise ValidationError("请上传 .csv 文件。")
        if uploaded.size > 5 * 1024 * 1024:
            raise ValidationError("文件不能超过 5 MB。")
        return uploaded


class CopyAdjustmentForm(forms.Form):
    action = forms.ChoiceField(choices=(("add", "增加副本"), ("retire", "下架可借副本")))
    quantity = forms.IntegerField(min_value=1, max_value=500, label="数量")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["action"].widget.attrs["class"] = "form-select"
        self.fields["quantity"].widget.attrs.update({"class": "form-control", "min": 1, "max": 500})


class AuthorForm(forms.ModelForm):
    class Meta:
        model = Author
        fields = ("author_name", "biography", "country")
        labels = {"author_name": "作者姓名", "biography": "简介", "country": "国家或地区"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ("category_name", "description")
        labels = {"category_name": "分类名称", "description": "分类说明"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class PublisherForm(forms.ModelForm):
    class Meta:
        model = Publisher
        fields = ("publisher_name", "address", "phone", "email")
        labels = {
            "publisher_name": "出版社名称",
            "address": "地址",
            "phone": "电话",
            "email": "邮箱",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
