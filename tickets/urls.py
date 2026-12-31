from django.urls import path    
from .views import CategoryListView,TicketListCreateView,TicketDetailView
from .views import CommentListCreateView


urlpatterns = [
    path('categories/', CategoryListView.as_view(), name='category-list'),
    path('tickets/', TicketListCreateView.as_view(), name='ticket-list-create'),
    path('tickets/<int:pk>/', TicketDetailView.as_view(), name='ticket-detail'),
    path('tickets/<int:ticket_id>/comments/', CommentListCreateView.as_view(), name='comment-list-create'),
]


from rest_framework.routers import SimpleRouter
from .knowledge import ArticleViewSet, ready

from .chats import ChatViewSet
from .desk import DeskViewSet, Templates, Categories

router = SimpleRouter()
router.register('chats', ChatViewSet, basename='chat')
router.register('knowledge', ArticleViewSet, basename='knowledge')
router.register('desk', DeskViewSet, basename='desk')
router.register('reply-templates', Templates, basename='reply-templates')
router.register('manage-categories', Categories, basename='manage-categories')
urlpatterns += [path('ready/', ready), *router.urls]


from .team import TeamSettings, Claim
urlpatterns += [path('team/settings/',TeamSettings.as_view()),path('claim/<int:pk>/',Claim.as_view())]

from .control import Control
urlpatterns.append(path("control/",Control.as_view()))

from .suite_api import Suite
urlpatterns.append(path("suite/",Suite.as_view()))
