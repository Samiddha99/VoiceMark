"""Indirect attainment of Course and Program Outcomes from exit feedback."""
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

PERCENT = [MinValueValidator(1), MaxValueValidator(100)]


class AttainmentRules(models.Model):
    """An outcome is reached by a student who rates it at least at the target rating.
    The share of such students decides the attainment level."""

    target_rating = models.PositiveSmallIntegerField(default=3, validators=[MinValueValidator(1), MaxValueValidator(5)])
    level_1 = models.PositiveSmallIntegerField("level 1 from (%)", default=50, validators=PERCENT)
    level_2 = models.PositiveSmallIntegerField("level 2 from (%)", default=60, validators=PERCENT)
    level_3 = models.PositiveSmallIntegerField("level 3 from (%)", default=70, validators=PERCENT)

    class Meta:
        abstract = True

    def check_levels(self):
        if not self.level_1 < self.level_2 < self.level_3:
            raise ValidationError({"level_3": "Each level needs a higher percentage than the one before it."})

    def level(self, share):
        return 3 if share >= self.level_3 else 2 if share >= self.level_2 else 1 if share >= self.level_1 else 0

    @property
    def rule_text(self):
        return (f"A student reaches an outcome by rating it {self.target_rating} or more. Level 1 from {self.level_1}% of "
                f"students, level 2 from {self.level_2}%, level 3 from {self.level_3}%.")
