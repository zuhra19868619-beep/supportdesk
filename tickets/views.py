from django.shortcuts import get_object_or_404
from rest_framework import generics
from rest_framework.filters import SearchFilter, OrderingFilter
from rest_framework.exceptions import PermissionDenied
from .models import Ticket, Comment, Category
from .serializers import CategorySerializer, TicketSerializer, CommentSerializer
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.permissions import IsAuthenticated
from django.utils import timezone
from django.contrib.auth import get_user_model
from .ai_service import generate_ai_response
import threading
from django.db import close_old_connections
import logging




logger = logging.getLogger(__name__)



def generate_ai_reply_background(ticket_id, conversation):
    close_old_connections()

    try:
        answer = generate_ai_response(conversation)

        if answer and answer.strip():
            ticket = Ticket.objects.get(id=ticket_id)

            Comment.objects.create(
                ticket=ticket,
                author=None,
                text=answer,
                is_ai=True
            )

    except Exception:
        logger.exception("AI response generation failed")

    finally:
        close_old_connections()




class CategoryListView(generics.ListAPIView):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    


class TicketListCreateView(generics.ListCreateAPIView):
    serializer_class = TicketSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        if self.request.user.role == 'manager':
            return Ticket.objects.all()
        return Ticket.objects.filter(author=self.request.user)
    filterset_fields = ['status', 'category']

    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    search_fields = ['title']
    ordering_fields = ['created_at']

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)

       


class TicketDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated]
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
    permission_classes = [IsAuthenticated]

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

            
            history = list(
                Comment.objects.filter(
                    ticket=ticket
                ).select_related('author').order_by('-created_at')[:10]
            )

            history.reverse()

            conversation = []

            for item in history:
                if item.author is None or item.author.role == 'manager':
                    role = 'assistant'
                else:
                    role = 'user'

                conversation.append({
                    "role": role,
                    "content": item.text
                })

            threading.Thread(
                target=generate_ai_reply_background,
                args=(ticket.id, conversation),
                daemon=True
            ).start()


            