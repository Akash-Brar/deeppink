from django import template
from markdown_it import MarkdownIt

register = template.Library()
md = MarkdownIt("commonmark")

@register.filter
def render_markdown(value):
    if not value:
        return ""
    return md.render(value)