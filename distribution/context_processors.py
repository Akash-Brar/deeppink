from .utils import serialize

app_name = "distribution"

def global_js_data(request):
    """
    For processing global data to embed in the html in base.html so we don't have to return it with every render.
    """
    if request.user.is_authenticated and hasattr(request.user, 'author'):
        author = request.user.author
        data = serialize(author)
        return {'author_data': data}
    return {}
    