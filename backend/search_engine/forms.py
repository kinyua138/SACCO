from django import forms


class UniversalSearchForm(forms.Form):
	q = forms.CharField(required=False, max_length=160, label="Search")
	start_date = forms.DateField(required=False, input_formats=["%Y-%m-%d"])
	end_date = forms.DateField(required=False, input_formats=["%Y-%m-%d"])
	min_amount = forms.DecimalField(required=False, max_digits=18, decimal_places=2, min_value=0)
	max_amount = forms.DecimalField(required=False, max_digits=18, decimal_places=2, min_value=0)

	def clean(self):
		cleaned_data = super().clean()
		start_date = cleaned_data.get("start_date")
		end_date = cleaned_data.get("end_date")
		min_amount = cleaned_data.get("min_amount")
		max_amount = cleaned_data.get("max_amount")
		if start_date and end_date and start_date > end_date:
			self.add_error("end_date", "End date must be on or after the start date.")
		if min_amount is not None and max_amount is not None and min_amount > max_amount:
			self.add_error("max_amount", "Maximum amount must be greater than or equal to the minimum.")
		return cleaned_data