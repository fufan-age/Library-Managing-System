from datetime import date

from django import forms
from django.utils import timezone

from .models import LibraryPolicy


class LibraryPolicyForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["default_loan_days"].widget.attrs.update({
            "class": "form-control",
            "min": "1",
            "step": "1",
        })

    class Meta:
        model = LibraryPolicy
        fields = ("default_loan_days",)
        labels = {"default_loan_days": "默认借阅期限（天）"}

    def clean_default_loan_days(self):
        days = self.cleaned_data["default_loan_days"]
        if days < 1:
            raise forms.ValidationError("借阅期限至少为 1 天。")
        latest_due_date = date.max - timezone.localdate()
        if days > latest_due_date.days:
            raise forms.ValidationError("借阅期限过长，无法计算应还日期。")
        return days
