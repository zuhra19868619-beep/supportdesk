from django.db import models

# Create your models here.

class Category(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

class Ticket(models.Model):
    rating = models.PositiveSmallIntegerField(null=True,blank=True)
    solution_draft = models.OneToOneField('Article',null=True,blank=True,on_delete=models.SET_NULL)
    STATUS_CHOICES = [
        ('new', 'New'),
        ('in_progress', 'In Progress'),
        ('resolved', 'Resolved'),
        ('closed', 'Closed'),
    ]
    
    title = models.CharField(max_length=200)
    description = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='new')
    ai_enabled = models.BooleanField(default=False)
    category = models.ForeignKey(Category, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    author = models.ForeignKey('users.User', on_delete=models.CASCADE, related_name='tickets')
    text = models.TextField()
    


class Comment(models.Model):
    reactions = models.JSONField(default=dict, blank=True)
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name='comments')
    author = models.ForeignKey(
    'users.User',
    on_delete=models.SET_NULL,
    null=True,
    blank=True
)
    text = models.TextField()
    is_ai = models.BooleanField(default=False)
    read_by_user_at = models.DateTimeField(null=True, blank=True)
    read_by_manager_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Article(models.Model):
    title = models.CharField(max_length=180)
    body = models.TextField(max_length=30000)
    published = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)


class DeskCase(models.Model):
    ticket = models.OneToOneField(Ticket, on_delete=models.CASCADE, related_name='desk')
    assignee = models.ForeignKey('users.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='cases')
    tags = models.JSONField(default=list)
    solved_at = models.DateTimeField(null=True, blank=True)


class TeamEntry(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name='team_entries')
    author = models.ForeignKey('users.User', null=True, on_delete=models.SET_NULL)
    text = models.TextField(max_length=2000)
    task = models.BooleanField(default=False)
    done = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)


class ReplyTemplate(models.Model):
    title = models.CharField(max_length=100, unique=True)
    body = models.TextField(max_length=3000)


class Presence(models.Model):
    user = models.OneToOneField('users.User', on_delete=models.CASCADE, related_name='presence')
    seen = models.DateTimeField()


class Attachment(models.Model):
    comment = models.OneToOneField(Comment, on_delete=models.CASCADE, related_name='attachment')
    filename = models.CharField(max_length=180)
    content = models.BinaryField()


class Policy(models.Model):
    prompt = models.TextField(blank=True, default='')
    chief = models.OneToOneField('users.User',null=True,blank=True,on_delete=models.SET_NULL,
                                 limit_choices_to={'role':'manager','operator__isnull':True})
    enabled = models.BooleanField(default=True)


class Operator(models.Model):
    user = models.OneToOneField('users.User', on_delete=models.CASCADE)
