from django.urls import path    
from .views import CategoryListView,TicketListCreateView,TicketDetailView
from .views import CommentListCreateView


urlpatterns = [
    path('categories/', CategoryListView.as_view(), name='category-list'),
    path('tickets/', TicketListCreateView.as_view(), name='ticket-list-create'),
    path('tickets/<int:pk>/', TicketDetailView.as_view(), name='ticket-detail'),
    path('tickets/<int:ticket_id>/comments/', CommentListCreateView.as_view(), name='comment-list-create'),
]
