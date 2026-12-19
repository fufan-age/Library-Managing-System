from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q

from .models import CATEGORY_NAME_MAX_LENGTH, Author, Book, Category, Publisher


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
        category = self.fields["category"]
        if self.instance.pk and self.instance.category_id:
            category.queryset = Category.all_objects.filter(
                Q(deleted_at__isnull=True) | Q(pk=self.instance.category_id)
            ).order_by("category_name")
            category.label_from_instance = lambda item: (
                f"{item.category_name}（回收站）" if item.deleted_at else item.category_name
            )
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
    file = forms.FileField(label="选择 CSV 文件", error_messages={"required": "请先选择要导入的 CSV 文件。"})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["file"].widget.attrs.update({"class": "form-control", "accept": ".csv,text/csv"})

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        if not uploaded.name.lower().endswith(".csv"):
            raise ValidationError("请上传 .csv 文件。")
        if uploaded.size > 5 * 1024 * 1024:
            raise ValidationError("文件不能超过 5 MB。")
        return uploaded


class MultipleImageInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    widget = MultipleImageInput

    def clean(self, data, initial=None):
        files = data if isinstance(data, (list, tuple)) else [data]
        cleaned = []
        for uploaded in files:
            if uploaded:
                if uploaded.size > 10 * 1024 * 1024:
                    raise ValidationError(f"图片 {uploaded.name} 不能超过 10 MB。")
                cleaned.append(super().clean(uploaded, initial))
        if not cleaned:
            raise ValidationError("请至少选择一张图书封面。")
        return cleaned


class CoverImportForm(forms.Form):
    files = MultipleImageField(
        label="选择图书封面",
        help_text="文件名必须是馆藏 ISBN，例如 9780441172719.jpg。可一次选择多张图片。",
    )
    replace_existing = forms.BooleanField(
        label="覆盖已有封面",
        required=False,
        help_text="不勾选时，已有封面的书目会跳过。",
    )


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
        fields = ("author_name", "biography", "country", "portrait_image")
        labels = {"author_name": "作者姓名", "biography": "简介", "country": "国家或地区", "portrait_image": "作者肖像"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class CategoryForm(forms.ModelForm):
    example_description = (
        "科幻作品以科学理论或技术设想为起点，探索未来社会、太空探索、人工智能等主题。"
        "本分类收录以科学推想推动情节的小说和相关作品。"
    )

    class Meta:
        model = Category
        fields = ("category_name", "description_limit", "description")
        labels = {"category_name": "分类名称", "description": "分类说明"}
        error_messages = {
            "category_name": {"max_length": f"分类名称最多 {CATEGORY_NAME_MAX_LENGTH} 个字符。"},
        }
        widgets = {"description": forms.Textarea(attrs={"rows": 5})}

    def __init__(self, data=None, *args, **kwargs):
        # Older clients submitted the two original fields only.
        if data is not None and "description_limit" not in data:
            data = data.copy()
            instance = kwargs.get("instance")
            data["description_limit"] = instance.description_limit if instance else Category.DescriptionLimit.STANDARD
        super().__init__(data, *args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-select" if isinstance(field.widget, forms.Select) else "form-control"


class BulkCategoryForm(forms.Form):
    names = forms.CharField(
        label="分类名称",
        strip=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 6}),
    )

    def clean_names(self):
        names = []
        for row, line in enumerate(self.cleaned_data["names"].splitlines(), start=1):
            name = line.strip()
            if len(name) > CATEGORY_NAME_MAX_LENGTH:
                raise ValidationError(f"第 {row} 行的分类名称最多 {CATEGORY_NAME_MAX_LENGTH} 个字符。")
            if name:
                names.append(name)
        names = list(dict.fromkeys(names))
        if not names:
            raise ValidationError("请填写至少一个分类名称。")
        if len(names) > 100:
            raise ValidationError("每批最多 100 个分类。")
        return names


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
