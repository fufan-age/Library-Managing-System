from PIL import Image, UnidentifiedImageError
from django import forms

from .models import CommunityPost


MAX_POST_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_POST_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


class CommunityPostForm(forms.ModelForm):
    class Meta:
        model = CommunityPost
        fields = ("title", "body", "image")
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control", "maxlength": 150, "placeholder": "帖子标题（可选）"}),
            "body": forms.Textarea(attrs={"class": "form-control", "rows": 4, "maxlength": 10000, "placeholder": "分享你对这本书的想法"}),
            "image": forms.ClearableFileInput(attrs={"class": "form-control", "accept": "image/jpeg,image/png,image/webp"}),
        }

    def clean_body(self):
        body = self.cleaned_data["body"].strip()
        if not body:
            raise forms.ValidationError("请填写帖子内容。")
        if len(body) > 10000:
            raise forms.ValidationError("帖子内容不能超过 10000 字。")
        return body

    def clean_title(self):
        return self.cleaned_data.get("title", "").strip()

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if not image:
            return image
        if image.size > MAX_POST_IMAGE_BYTES:
            raise forms.ValidationError("图片大小不能超过 5 MB。")

        try:
            with Image.open(image) as decoded_image:
                if decoded_image.format not in ALLOWED_POST_IMAGE_FORMATS:
                    raise forms.ValidationError("图片仅支持 JPEG、PNG 或 WebP 格式。")
                decoded_image.verify()
        except forms.ValidationError:
            raise
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
            raise forms.ValidationError("无法读取该图片，请选择有效的 JPEG、PNG 或 WebP 图片。") from exc

        image.seek(0)
        return image


class PostCommentForm(forms.Form):
    body = forms.CharField(
        max_length=2000,
        strip=True,
        widget=forms.TextInput(attrs={"class": "form-control", "maxlength": 2000, "placeholder": "写下回复"}),
    )

    def clean_body(self):
        body = self.cleaned_data["body"].strip()
        if not body:
            raise forms.ValidationError("请填写回复内容。")
        return body
