from django.db import models


class Place(models.Model):
    name = models.CharField(max_length=100)
    state = models.CharField(max_length=2)
    # normalized name used for lookups, see places.normalize
    key = models.CharField(max_length=100)
    lat = models.FloatField()
    lng = models.FloatField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["state", "key"], name="unique_place"),
        ]

    def __str__(self):
        return f"{self.name}, {self.state}"


class Station(models.Model):
    opis_id = models.PositiveIntegerField(unique=True)
    name = models.CharField(max_length=100)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2)
    price = models.FloatField(help_text="USD per gallon")
    lat = models.FloatField()
    lng = models.FloatField()

    def __str__(self):
        return f"{self.name} ({self.city}, {self.state})"
