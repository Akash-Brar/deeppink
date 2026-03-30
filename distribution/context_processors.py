from .helpers.utils import *
from .classes.models import Notification, Entry
from django.contrib.contenttypes.models import ContentType

app_name = "distribution"

def global_js_data(request):
    """
    For processing global data to embed in the html in base.html so we don't have to return it with every render.
    """
    if request.user.is_authenticated and hasattr(request.user, 'author'):
        author = request.user.author
        data = serialize(author)
        entry_type = ContentType.objects.get_for_model(Entry)
        inbox_count = Notification.objects.filter(recipient=author).exclude(content_type=entry_type).count()
        return {'author_data': data, 'inbox_count': inbox_count}
    return {}
    