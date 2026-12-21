from django.shortcuts import get_object_or_404
from rest_framework import generics
from rest_framework.filters import SearchFilter, OrderingFilter
from rest_framework.exceptions import PermissionDenied
from .models import Ticket, Comment, Category
from .serializers import CategorySerializer, TicketSerializer, CommentSerializer
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.permissions import IsAuthenticated
from django.utils import timezone
from django.db import transaction
from .chats import schedule
from .team import CustomerOrChief, policy


class CategoryListView(generics.ListAPIView):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    


class TicketListCreateView(generics.ListCreateAPIView):
    serializer_class = TicketSerializer
    permission_classes = [CustomerOrChief]

    def get_queryset(self):
        if self.request.user.role == 'manager':
            return Ticket.objects.all()
        return Ticket.objects.filter(author=self.request.user)
    filterset_fields = ['status', 'category']

    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    search_fields = ['title']
    ordering_fields = ['created_at']

    def perform_create(self, serializer):
        serializer.save(author=self.request.user, ai_enabled=policy().enabled and self.request.user.role=="user")

       


class TicketDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [CustomerOrChief]
    serializer_class = TicketSerializer

    def get_queryset(self):
        if self.request.user.role == 'manager':
            return Ticket.objects.all()
        return Ticket.objects.filter(author=self.request.user)

    def perform_destroy(self, instance):
        if self.request.user.role != 'manager' and instance.status != 'new':
            raise PermissionDenied("You cannot delete this ticket.")
        instance.delete()

    def perform_update(self, serializer):
        if self.request.user.role != 'manager':
            if serializer.instance.status != 'new':
                raise PermissionDenied("You cannot update this ticket.")

            if 'status' in serializer.validated_data:
                raise PermissionDenied("Only managers can change ticket status.")

        serializer.save()

class CommentListCreateView(generics.ListCreateAPIView):
    serializer_class = CommentSerializer
    permission_classes = [CustomerOrChief]

    def get_queryset(self):
        ticket_id = self.kwargs['ticket_id']

        if self.request.user.role == 'manager':
            comments = Comment.objects.filter(ticket_id=ticket_id)

            comments.filter(
                author__role='user',
                read_by_manager_at__isnull=True
            ).update(
                read_by_manager_at=timezone.now()
            )

            return comments

        return Comment.objects.filter(
            ticket_id=ticket_id,
            ticket__author=self.request.user
        )

    def perform_create(self, serializer):
        ticket = get_object_or_404(
            Ticket,
            id=self.kwargs['ticket_id']
        )

        if self.request.user.role != 'manager' and ticket.author != self.request.user:
            raise PermissionDenied("You cannot comment on this ticket.")

        if ticket.status == 'closed':
            raise PermissionDenied("This ticket is closed.")

        serializer.save(
            author=self.request.user,
            ticket=ticket
        )

        # ИИ отвечает только на сообщения пользователя
        if ticket.ai_enabled and self.request.user.role == 'user':
            transaction.on_commit(lambda: schedule(serializer.instance))
