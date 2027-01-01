from django.db import models

# Create your models here.

class Category(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

class Ticket(models.Model):
    priority = models.PositiveSmallIntegerField(default=1,db_index=True)
    rating_requested = models.BooleanField(default=False)
    rating = models.PositiveSmallIntegerField(null=True,blank=True)
    draft_checked = models.DateTimeField(null=True, blank=True)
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
    tone=models.PositiveSmallIntegerField(null=True)
    tone_ai=models.BooleanField(default=False)
    reactions = models.JSONField(default=dict, blank=True)
    client_key = models.CharField(max_length=40, blank=True, default='')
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
    voice_meta = models.JSONField(default=dict, blank=True)
    voice_text = models.TextField(blank=True, default="")
    voice_started = models.DateTimeField(null=True, blank=True)


class Policy(models.Model):
    strategy=models.CharField(max_length=20,default="load")
    auto_assign = models.BooleanField(default=False)
    capacity = models.PositiveSmallIntegerField(default=5)
    weights = models.JSONField(default=dict,blank=True)
    threshold = models.PositiveSmallIntegerField(default=5)
    targets = models.JSONField(default=list,blank=True)
    disabled_features = models.JSONField(default=list,blank=True)
    prompt = models.TextField(blank=True, default='')
    chief = models.OneToOneField('users.User',null=True,blank=True,editable=False,on_delete=models.PROTECT,
                                 limit_choices_to={'role':'manager','operator__isnull':True})
    enabled = models.BooleanField(default=True)


class Operator(models.Model):
    preferences=models.JSONField(default=dict,blank=True)
    last_pick=models.DateTimeField(null=True,blank=True)
    analytics=models.BooleanField(default=False)
    user = models.OneToOneField('users.User', on_delete=models.CASCADE)


class DeskEvent(models.Model):
    created = models.DateTimeField(auto_now_add=True,db_index=True)
    actor = models.ForeignKey("users.User",null=True,on_delete=models.SET_NULL)
    ticket = models.ForeignKey(Ticket,null=True,on_delete=models.CASCADE)
    kind = models.CharField(max_length=48,db_index=True)
    detail = models.CharField(max_length=160,blank=True)


class ModelCall(models.Model):
    created = models.DateTimeField(auto_now_add=True,db_index=True)
    feature = models.CharField(max_length=40)
    elapsed = models.PositiveIntegerField()
    tokens = models.PositiveIntegerField(null=True)
    cached = models.BooleanField(default=False)
    ok = models.BooleanField()
    # Usage ledger fields (no prompts, answers or secrets are ever stored here).
    provider = models.CharField(max_length=40, blank=True, default="")
    model = models.CharField(max_length=120, blank=True, default="")
    request_id = models.CharField(max_length=80, blank=True, default="")
    input_tokens = models.PositiveIntegerField(null=True, blank=True)
    output_tokens = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=12, default="ok")  # ok | error | limit | cached
    http_status = models.PositiveSmallIntegerField(null=True, blank=True)
    environment = models.CharField(max_length=12, default="production", db_index=True)  # production | test

    class Meta:
        constraints = [models.UniqueConstraint(fields=["provider", "request_id"], condition=~models.Q(request_id=""),
                                               name="unique_provider_request")]


class ReportThread(models.Model):
    owner = models.ForeignKey("users.User",on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    entries = models.JSONField(default=list)
    updated = models.DateTimeField(auto_now=True)


class Incident(models.Model):
    excluded=models.ManyToManyField(Ticket,related_name="excluded_incidents",blank=True)
    topic=models.CharField(max_length=120)
    category=models.ForeignKey(Category,on_delete=models.PROTECT)
    opened=models.DateTimeField(auto_now_add=True)
    active=models.BooleanField(default=True)
    state=models.CharField(max_length=40,default="Обнаружен")
    severity=models.CharField(max_length=30,default="Средний")
    cases=models.ManyToManyField(Ticket,related_name="incidents")
    owner=models.ForeignKey("users.User",null=True,on_delete=models.SET_NULL)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["topic","category"],condition=models.Q(active=True),name="unique_current_topic")]


class Revision(models.Model):
    article=models.ForeignKey(Article,on_delete=models.CASCADE,related_name="versions")
    title=models.CharField(max_length=180)
    body=models.TextField()
    saved=models.DateTimeField(auto_now_add=True)
    actor=models.ForeignKey("users.User",null=True,on_delete=models.SET_NULL)


class Rule(models.Model):
    enabled=models.BooleanField(default=False)
    minutes=models.PositiveSmallIntegerField()
    priority=models.PositiveSmallIntegerField()
    raise_to=models.PositiveSmallIntegerField()
    processed=models.ManyToManyField(Ticket,blank=True)


class QualityReview(models.Model):
    ticket=models.OneToOneField(Ticket,on_delete=models.CASCADE,related_name="review")
    due=models.DateTimeField(db_index=True)
    attempts=models.PositiveSmallIntegerField(default=0)
    result=models.JSONField(default=dict)
    status=models.CharField(max_length=16,default="pending")
    override=models.PositiveSmallIntegerField(null=True)
    comment=models.CharField(max_length=1000,blank=True)
    reviewer=models.ForeignKey("users.User",null=True,on_delete=models.SET_NULL)


class DraftSchedule(models.Model):
    enabled = models.BooleanField(default=False)
    due = models.DateTimeField(null=True)
    status = models.CharField(max_length=120, default="Выключено")


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionError("Agent audit log is append-only")

    def delete(self):
        raise PermissionError("Agent audit log is append-only")

    def bulk_update(self, *args, **kwargs):
        raise PermissionError("Agent audit log is append-only")


class AgentAction(models.Model):
    """What an AI agent actually did. Stores a short verifiable explanation and sources, never hidden reasoning or secrets."""
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    agent = models.CharField(max_length=40, db_index=True, default="auto-reply")
    ticket = models.ForeignKey(Ticket, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    customer = models.ForeignKey("users.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=24, db_index=True)       # answer | clarify | greeting | thanks | handoff | draft | ...
    outcome = models.CharField(max_length=12, db_index=True)    # ok | handoff | blocked | error
    summary = models.CharField(max_length=300)
    sources = models.JSONField(default=list, blank=True)       # [{"id": 3, "title": "..."}]

    objects = AppendOnlyQuerySet.as_manager()

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionError("Agent audit log is append-only")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Agent audit log is append-only")


class CustomerProfile(models.Model):
    """Minimal per-customer memory. Every value says whether it is confirmed by records/staff or only inferred."""
    user = models.OneToOneField("users.User", on_delete=models.CASCADE, related_name="ai_profile")
    language = models.CharField(max_length=8, blank=True, default="")      # ru | uz | en
    language_status = models.CharField(max_length=10, blank=True, default="")  # confirmed | inferred
    brevity = models.CharField(max_length=8, blank=True, default="")       # short | detailed
    brevity_status = models.CharField(max_length=10, blank=True, default="")
    updated = models.DateTimeField(null=True, blank=True)
    corrected_by = models.ForeignKey("users.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")


class ProfileFact(models.Model):
    profile = models.ForeignKey(CustomerProfile, on_delete=models.CASCADE, related_name="facts")
    kind = models.CharField(max_length=16)   # repeat | open | solution
    text = models.CharField(max_length=200)
    status = models.CharField(max_length=10, default="confirmed")  # confirmed | inferred
    ticket = models.ForeignKey(Ticket, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    seen = models.DateTimeField()
    hidden = models.BooleanField(default=False)  # removed by staff; never rebuilt
    key = models.CharField(max_length=80)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["profile", "kind", "key"], name="unique_profile_fact")]


class ApprovedExample(models.Model):
    """A staff-approved correction that passed the programmatic checks. Stored for review; never used for automatic training."""
    created = models.DateTimeField(auto_now_add=True)
    question = models.CharField(max_length=500)
    answer = models.CharField(max_length=700)
    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="+")
    approved_by = models.ForeignKey("users.User", null=True, on_delete=models.SET_NULL, related_name="+")


class DigitalAgent(models.Model):
    name = models.CharField(max_length=60, unique=True)
    specialization = models.CharField(max_length=80, blank=True)
    active_version = models.ForeignKey("AgentVersion", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    is_live = models.BooleanField(default=False)  # only one agent may drive production replies
    created = models.DateTimeField(auto_now_add=True)


class AgentVersion(models.Model):
    agent = models.ForeignKey(DigitalAgent, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    config = models.JSONField(default=dict)
    created = models.DateTimeField(auto_now_add=True)
    author = models.ForeignKey("users.User", null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["agent", "number"], name="unique_agent_version")]


class LabRun(models.Model):
    created = models.DateTimeField(auto_now_add=True)
    actor = models.ForeignKey("users.User", null=True, on_delete=models.SET_NULL, related_name="+")
    label = models.CharField(max_length=80)
    config = models.JSONField(default=dict)
    report = models.JSONField(default=dict)
