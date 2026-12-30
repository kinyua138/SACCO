import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe


register = template.Library()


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
