"""Passage à l'IA du lab (chantier « modal-ia », I4) — schéma.

`AIProviderConfig` (table `ai_provider_configs`, clés d'IA par utilisateur et par
fournisseur) : retirée, après avoir été vidée par 0023.
"""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0023_purger_cles_ia'),
    ]

    operations = [
        migrations.DeleteModel(name='AIProviderConfig'),
    ]
