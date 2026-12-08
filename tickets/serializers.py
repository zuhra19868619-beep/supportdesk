from rest_framework import serializers
from .models import Ticket, Comment, Category

class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ( 'id', 'name', 'description')
     

class TicketSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ticket
        read_only_fields = ('author', 'created_at', 'updated_at')
        fields = ('id', 'title', 'description', 'status', 'category', 'author', 'created_at', 'updated_at', 'ai_enabled')

    def validate_status(self, value):
        request = self.context.get('request')

        if request and request.user.role != 'manager':
            if self.instance and value != self.instance.status:
                raise serializers.ValidationError(
                    "Only managers can change ticket status."
                )

            if not self.instance and value != 'new':
                raise serializers.ValidationError(
                    "New tickets must have status 'new'."
                )

        return value

    def validate_ai_enabled(self, value):
        request = self.context.get('request')

        if request and request.user.role != 'manager':
            raise serializers.ValidationError(
                 "Only managers can control AI."
             )

        return value



class CommentSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()

    def get_author_name(self, obj):
        if obj.is_ai:
            return "ИИ-помощник"

        if obj.author is None:
            return "Поддержка"

        full_name = obj.author.get_full_name()
        return full_name or obj.author.username or obj.author.email

    class Meta:
        model = Comment
        read_only_fields = ('author', 'created_at', 'ticket')
        fields = ('id', 'text', 'author', 'author_name', 'created_at', 'ticket')