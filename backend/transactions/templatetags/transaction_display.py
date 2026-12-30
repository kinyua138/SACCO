import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe


register = template.Library()


@register.filter(name="kes")
def kes(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "KES 0.00"
    sign = "-" if number < 0 else ""
    absolute = abs(number)
    whole, separator, decimals = f"{absolute:.2f}".partition(".")
    whole_with_commas = f"{int(whole):,}"
    return f"KES {sign}{whole_with_commas}{separator}{decimals}"


@register.filter(name="highlight_initials")
def highlight_initials(value):
    text = escape(value or "")
    highlighted = re.sub(
        r"(?i)(?<![A-Z])([A-Z]{1,4})(?![A-Z])",
        lambda match: (
            f'<span class="initial-marker">{match.group(1)}</span>'
            if match.group(1).upper() == "LP"
            else match.group(1)
        ),
        str(text),
    )
    return mark_safe(highlighted)
