from django.http import HttpResponse


class HealthCheckMiddleware:
    """Answer ``/healthz`` before host validation.

    Load balancers probe tasks by private IP, which isn't (and can't be) in
    ALLOWED_HOSTS. Running first means the probe never reaches get_host().
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/healthz":
            return HttpResponse("ok", content_type="text/plain")
        return self.get_response(request)
