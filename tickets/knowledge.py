from django.db import DatabaseError
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from .retrieval import retrieve
from .team import ChiefOnly
from .models import Policy, Operator
from rest_framework.filters import SearchFilter
from rest_framework.permissions import BasePermission

from users.models import ManagerCode
from .models import Article, DeskCase, Presence, ReplyTemplate, TeamEntry, Attachment


class ManagerOnly(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == 'manager'


class ArticleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Article
        fields = ('id', 'title', 'body', 'published', 'updated_at')


class ArticleViewSet(viewsets.ModelViewSet):
    permission_classes = [ChiefOnly]
    serializer_class = ArticleSerializer

    def perform_update(self, serializer):
        from django.db import transaction
        from .models import Revision
        with transaction.atomic():
            old=Article.objects.select_for_update().get(pk=serializer.instance.pk)
            Revision.objects.create(article=old,title=old.title,body=old.body,actor=self.request.user)
            serializer.instance=old
            serializer.save()

    queryset = Article.objects.order_by('-updated_at', '-pk')
    filter_backends = [SearchFilter]
    search_fields = ['title', 'body']

    @action(detail=False, methods=['post'])
    def preview(self, request):
        question = serializers.CharField(max_length=1500).run_validation(request.data.get('question'))
        return Response(retrieve(question))


@never_cache
def ready(request):
    try:
        for table in (Article, DeskCase, Presence, ReplyTemplate, TeamEntry, Attachment, Policy, Operator):
            table.objects.exists()
        ManagerCode.objects.exists()
    except DatabaseError:
        return JsonResponse({'ready': False}, status=503)
    return JsonResponse({'ready': True})
