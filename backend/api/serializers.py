from django.conf import settings
from rest_framework import serializers

from .models import (
    Artifact,
    ArtifactEffect,
    Block,
    BlockDrop,
    Character,
    Department,
    DepthTier,
    DepthTierBlockRate,
    DepthTierMonsterSpawn,
    GameMap,
    Item,
    Monster,
    MonsterDrop,
    MonsterSkill,
    Portal,
    Projectile,
    RecipeIngredient,
    RigTemplate,
    SpriteAsset,
    StatusEffect,
    Tool,
    UserRecord,
    Weapon,
    WeaponProjectile,
    World,
)


class DepartmentSerializer(serializers.ModelSerializer):
    member_count = serializers.IntegerField(source='members.count', read_only=True)

    class Meta:
        model = Department
        fields = ['id', 'name', 'description', 'member_count']


class UserRecordSerializer(serializers.ModelSerializer):
    department = DepartmentSerializer(read_only=True)

    class Meta:
        model = UserRecord
        # Pas l'adresse : cette liste est lisible par tout membre du groupe et
        # aucun écran ne s'en sert. Chacun lit la sienne par /api/me/.
        fields = ['display_name', 'department', 'registered_at']


# ──────────────────────────────────────────────────────────────────────────────
# CRAFT-LAB — Lot 1 : édition du catalogue
# ──────────────────────────────────────────────────────────────────────────────


def _icon_url(icon_path: str) -> str | None:
    """
    Chemin storage relatif (pas de domaine, pas de préfixe Caddy '/storage-api'
    — c'est au frontend de préfixer avec son storageApiUrl et d'ajouter le
    token, cf. `ApiService.iconUrl()`) — même forme que `LabStorage.url()`
    d'atelier-3d, le seul des trois patrons du lab réellement vérifié en
    usage (cf. mémoire de session : carto-lab construit une URL absolue mais
    ne l'utilise jamais nulle part).
    """
    if not icon_path:
        return None
    return f'/api/files/{settings.STORAGE_NAMESPACE}/content/{icon_path}'


def probabilite(value):
    """Borne à [0, 1] les quatre grandeurs que le jeu lit comme des probabilités
    ou des poids (`chance`, `rate`, `spawn_chance`, `void_rate` — saisies entre 0
    et 1 dans l'interface, comparées à `Math.random()` ou multipliées au bruit du
    terrain). Écrit en double inégalité pour refuser aussi NaN, que des
    validateurs min/max laisseraient passer."""
    if not 0 <= value <= 1:
        raise serializers.ValidationError('Doit être compris entre 0 et 1.')


class StatusEffectSerializer(serializers.ModelSerializer):
    class Meta:
        model = StatusEffect
        fields = ['id', 'code', 'name', 'description']


class ItemSerializer(serializers.ModelSerializer):
    """
    Lecture seule, tout le catalogue confondu — sert aux sélecteurs
    inter-catégories (ingrédient d'une recette, objet dropé par un block...),
    jamais à créer/modifier un objet directement (cf. WeaponViewSet et
    consorts, qui créent l'Item ET son extension de catégorie ensemble).
    """

    icon_url = serializers.SerializerMethodField()

    class Meta:
        model = Item
        fields = ['id', 'name', 'category', 'icon_path', 'icon_url']
        read_only_fields = fields

    def get_icon_url(self, obj) -> str | None:
        return _icon_url(obj.icon_path)


class RecipeIngredientSerializer(serializers.ModelSerializer):
    ingredient_name = serializers.CharField(source='ingredient.name', read_only=True)
    ingredient_category = serializers.CharField(source='ingredient.category', read_only=True)

    class Meta:
        model = RecipeIngredient
        fields = ['id', 'ingredient', 'ingredient_name', 'ingredient_category', 'quantity']
        # Au moins 1, comme dans l'interface (min="1") : une ligne à 0 rendait
        # l'objet fabricable sans rien consommer.
        extra_kwargs = {'quantity': {'min_value': 1}}


class BlockDropSerializer(serializers.ModelSerializer):
    dropped_item_name = serializers.CharField(source='dropped_item.name', read_only=True)

    class Meta:
        model = BlockDrop
        fields = ['id', 'dropped_item', 'dropped_item_name', 'quantity', 'chance']
        extra_kwargs = {'chance': {'validators': [probabilite]}, 'quantity': {'min_value': 1}}


class ArtifactEffectSerializer(serializers.ModelSerializer):
    effect_type_display = serializers.CharField(source='get_effect_type_display', read_only=True)

    class Meta:
        model = ArtifactEffect
        fields = ['id', 'effect_type', 'effect_type_display', 'parameters']


class WeaponProjectileSerializer(serializers.ModelSerializer):
    projectile_name = serializers.CharField(source='projectile.item.name', read_only=True)

    class Meta:
        model = WeaponProjectile
        fields = ['id', 'projectile', 'projectile_name', 'consumption_per_shot']
        extra_kwargs = {'consumption_per_shot': {'min_value': 1}}


class ItemExtensionSerializer(serializers.ModelSerializer):
    """
    Base commune aux 5 catégories d'objets (Weapon/Projectile/Artifact/Tool/
    Block) : chacune est une extension 1-1 d'un Item (cf. api/models.py).
    Gère la création/mise à jour combinée Item + extension en un seul appel,
    pour qu'un formulaire d'édition corresponde à un seul appel API — même
    principe que `Plat` (restauration), qui est lui une table unique. Les
    listes associées à l'Item (recette de craft, et pour Block/Artifact/Weapon
    leurs enfants propres) sont gérées via des actions dédiées sur le
    ViewSet (cf. `ItemCategoryViewSetMixin` dans views.py), pas ici.

    Chaque sous-classe fixe uniquement `item_category` (`Item.Category.*`).
    """

    item_category: str = ''

    id = serializers.IntegerField(source='item.id', read_only=True)
    name = serializers.CharField(source='item.name')
    description = serializers.CharField(source='item.description', required=False, allow_blank=True)
    icon_path = serializers.CharField(source='item.icon_path', read_only=True)
    icon_url = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(source='item.created_at', read_only=True)
    updated_at = serializers.DateTimeField(source='item.updated_at', read_only=True)

    def get_icon_url(self, obj) -> str | None:
        return _icon_url(obj.item.icon_path)

    def validate(self, attrs):
        item_data = attrs.get('item') or {}
        name = item_data.get('name')
        if name:
            qs = Item.objects.filter(name=name)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.item_id)
            if qs.exists():
                raise serializers.ValidationError(
                    {'name': 'Un objet du catalogue porte déjà ce nom.'},
                )
        return attrs

    def create(self, validated_data):
        item_data = validated_data.pop('item')
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        item = Item.objects.create(
            category=self.item_category,
            created_by_email=getattr(user, 'email', '') or '',
            **item_data,
        )
        return self.Meta.model.objects.create(item=item, **validated_data)

    def update(self, instance, validated_data):
        item_data = validated_data.pop('item', {})
        for attr, value in item_data.items():
            setattr(instance.item, attr, value)
        instance.item.save()
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance


class WeaponSerializer(ItemExtensionSerializer):
    item_category = Item.Category.WEAPON

    class Meta:
        model = Weapon
        fields = [
            'id', 'name', 'description', 'icon_path', 'icon_url', 'style', 'damage',
            'attack_range', 'attack_rate', 'created_at', 'updated_at',
        ]


class ProjectileSerializer(ItemExtensionSerializer):
    item_category = Item.Category.PROJECTILE

    class Meta:
        model = Projectile
        fields = [
            'id', 'name', 'description', 'icon_path', 'icon_url', 'damage', 'effects', 'speed',
            'created_at', 'updated_at',
        ]


class ArtifactSerializer(ItemExtensionSerializer):
    item_category = Item.Category.ARTIFACT

    class Meta:
        model = Artifact
        fields = ['id', 'name', 'description', 'icon_path', 'icon_url', 'created_at', 'updated_at']


class ToolSerializer(ItemExtensionSerializer):
    item_category = Item.Category.TOOL

    class Meta:
        model = Tool
        fields = [
            'id', 'name', 'description', 'icon_path', 'icon_url', 'tool_type', 'power',
            'speed', 'created_at', 'updated_at',
        ]


class BlockSerializer(ItemExtensionSerializer):
    item_category = Item.Category.BLOCK

    contact_status_effect_name = serializers.CharField(
        source='contact_status_effect.name', read_only=True, default=None,
    )

    class Meta:
        model = Block
        fields = [
            'id', 'name', 'description', 'icon_path', 'icon_url', 'is_generated', 'is_liquid',
            'hardness', 'flow_behavior', 'contact_status_effect',
            'contact_status_effect_name', 'created_at', 'updated_at',
        ]


# ──────────────────────────────────────────────────────────────────────────────
# CRAFT-LAB — Lot 4 : monstres et cartes
# ──────────────────────────────────────────────────────────────────────────────


class MonsterSkillSerializer(serializers.ModelSerializer):
    class Meta:
        model = MonsterSkill
        fields = ['id', 'name', 'description', 'parameters']


class MonsterDropSerializer(serializers.ModelSerializer):
    dropped_item_name = serializers.CharField(source='dropped_item.name', read_only=True)

    class Meta:
        model = MonsterDrop
        fields = ['id', 'dropped_item', 'dropped_item_name', 'quantity', 'chance']
        extra_kwargs = {'chance': {'validators': [probabilite]}, 'quantity': {'min_value': 1}}


class MonsterSerializer(serializers.ModelSerializer):
    """
    Contrairement aux 5 catégories d'objets, un Monster n'est pas une
    extension d'Item (cf. api/models.py) — name/description/icon_path lui
    sont propres, pas de recette de craft, mais les mêmes enfants
    (skills/drops) et la même génération d'icône que le reste du catalogue.
    """

    icon_url = serializers.SerializerMethodField()
    projectile_name = serializers.CharField(source='projectile.item.name', read_only=True, default=None)

    class Meta:
        model = Monster
        fields = [
            'id', 'name', 'description', 'icon_path', 'icon_url', 'level', 'hp',
            'detection_range', 'detection_condition', 'attack_type', 'attack_damage',
            'attack_rate', 'attack_range_tiles', 'projectile', 'projectile_name',
            'movement_patterns', 'move_speed', 'chase_speed', 'jump_strength', 'rig',
            'created_at', 'updated_at',
        ]

    def get_icon_url(self, obj) -> str | None:
        return _icon_url(obj.icon_path)

    def validate_rig(self, rig):
        """Lot 13 : `parts[].parentId` doit désigner une autre pièce du même montage, sans cycle.
        Le reste du JSON reste libre (cf. Monster.rig) — seul `parentId` est contrôlé ici."""
        parts = rig.get('parts') if isinstance(rig, dict) else None
        if not isinstance(parts, list):
            return rig
        ids = {p['id'] for p in parts if isinstance(p, dict) and isinstance(p.get('id'), str)}
        parents = {}
        for p in parts:
            if not isinstance(p, dict) or p.get('parentId') in (None, ''):
                continue
            pid = p.get('id')
            parent = p['parentId']
            if not isinstance(pid, str) or not isinstance(parent, str):
                raise serializers.ValidationError('parentId : identifiants de pièce invalides.')
            if parent == pid:
                raise serializers.ValidationError(f'La pièce « {pid} » ne peut pas être son propre parent.')
            if parent not in ids:
                raise serializers.ValidationError(f'parentId « {parent} » : aucune pièce de ce montage.')
            parents[pid] = parent
        for start in parents:
            seen, cur = {start}, parents[start]
            while cur is not None:
                if cur in seen:
                    raise serializers.ValidationError('Cycle de parenté dans le squelette.')
                seen.add(cur)
                cur = parents.get(cur)
        return rig


class GameMapSerializer(serializers.ModelSerializer):
    class Meta:
        model = GameMap
        fields = ['id', 'name', 'description', 'created_at', 'updated_at']


class DepthTierBlockRateSerializer(serializers.ModelSerializer):
    block_name = serializers.CharField(source='block.item.name', read_only=True)

    class Meta:
        model = DepthTierBlockRate
        fields = ['id', 'block', 'block_name', 'rate']
        extra_kwargs = {'rate': {'validators': [probabilite]}}


class DepthTierMonsterSpawnSerializer(serializers.ModelSerializer):
    monster_name = serializers.CharField(source='monster.name', read_only=True)

    class Meta:
        model = DepthTierMonsterSpawn
        fields = ['id', 'monster', 'monster_name', 'spawn_chance']
        extra_kwargs = {'spawn_chance': {'validators': [probabilite]}}


class DepthTierSerializer(serializers.ModelSerializer):
    """
    CRUD direct (pas de combinaison Item+extension ici, DepthTier est déjà
    une table simple) — `block_rates`/`monster_spawns` restent gérés via des
    actions dédiées sur DepthTierViewSet, même patron que `recipe`/`drops`.
    """

    class Meta:
        model = DepthTier
        fields = ['id', 'game_map', 'depth_index', 'void_rate']
        extra_kwargs = {'void_rate': {'validators': [probabilite]}}


# ──────────────────────────────────────────────────────────────────────────────
# CRAFT-LAB — Lot 10 : bibliothèque d'assets centralisée
# ──────────────────────────────────────────────────────────────────────────────


class SpriteAssetSerializer(serializers.ModelSerializer):
    """
    `asset_url` est le seul point de résolution : cc0-bundled renvoie un chemin relatif STATIQUE
    (assets/sprite-library/<file_path>, aucune requête storage), tout le reste passe par storage
    (même forme que `_icon_url` — le frontend le préfixe avec storageApiUrl + token, cf.
    ApiService.spriteAssetUrl). `file_path`/`source` sont en lecture seule : dérivés côté serveur au
    moment de la création (cf. SpriteAssetViewSet.create), jamais choisis librement par le client —
    `cc0-bundled` en particulier est réservé à la commande d'import, jamais exposé en écriture ici.
    """

    asset_url = serializers.SerializerMethodField()

    class Meta:
        model = SpriteAsset
        fields = [
            'id', 'name', 'category', 'slot_hint', 'file_path', 'asset_url', 'source',
            'tags', 'created_by_email', 'created_at', 'updated_at',
        ]
        read_only_fields = ['file_path', 'source', 'created_by_email', 'created_at', 'updated_at']

    def get_asset_url(self, obj) -> str:
        if obj.source == SpriteAsset.Source.CC0_BUNDLED:
            return f'assets/sprite-library/{obj.file_path}'
        return _icon_url(obj.file_path) or ''


# ──────────────────────────────────────────────────────────────────────────────
# CRAFT-LAB — Lot 11 : gabarits de monstre
# ──────────────────────────────────────────────────────────────────────────────


class RigTemplateSerializer(serializers.ModelSerializer):
    """
    Lecture seule côté API (pas de UI d'édition de gabarit dans ce lot — RigTemplate est semé par
    migration, cf. `0016_rigtemplate_bipede.py`). `default_skills` est exposé pour transparence
    mais n'est consommé que côté serveur (`MonsterViewSet.apply_template`), jamais interprété par
    le frontend.
    """

    class Meta:
        model = RigTemplate
        fields = ['id', 'name', 'description', 'slots', 'default_skills', 'created_at']
        read_only_fields = fields


# ──────────────────────────────────────────────────────────────────────────────
# CRAFT-LAB — Lot 5 : portails
# ──────────────────────────────────────────────────────────────────────────────


class PortalSerializer(serializers.ModelSerializer):
    """
    CRUD direct (comme GameMap/DepthTier — Portal n'est pas un Item). Pas
    d'icône (cahier des charges section 2 : l'assistant image couvre
    objets/blocks/monstres, pas cartes/portails) — seule la suggestion IA
    texte s'applique ici (cf. catalogue_ai.py, spec 'portal').
    """

    destination_map_name = serializers.CharField(source='destination_map.name', read_only=True, default=None)

    class Meta:
        model = Portal
        fields = [
            'id', 'name', 'description', 'frame_pattern', 'destination_map',
            'destination_map_name', 'created_at', 'updated_at',
        ]


# ──────────────────────────────────────────────────────────────────────────────
# CRAFT-LAB — Lot 7 : persistance des mondes et personnages
# ──────────────────────────────────────────────────────────────────────────────


class WorldSerializer(serializers.ModelSerializer):
    """
    Utilisé pour la liste (`GET /api/worlds/`) — délibérément SANS
    `generation_rules`/`block_diff` (potentiellement volumineux, inutiles
    pour un simple choix de partie à reprendre). Voir WorldDetailSerializer
    pour le détail complet, chargé une fois la partie choisie.
    """

    class Meta:
        model = World
        fields = ['id', 'name', 'source_map_name', 'seed', 'created_by_email', 'created_at', 'updated_at']
        read_only_fields = ['created_by_email', 'created_at', 'updated_at']


class WorldDetailSerializer(WorldSerializer):
    class Meta(WorldSerializer.Meta):
        fields = WorldSerializer.Meta.fields + ['generation_rules', 'block_diff']


class CharacterSerializer(serializers.ModelSerializer):
    # Les 5 skins du pack Kenney (cf. PLAYER_SKINS côté frontend) ; vide toléré comme le modèle.
    appearance_skin = serializers.ChoiceField(
        choices=['adventurer', 'female', 'player', 'soldier', 'zombie'],
        allow_blank=True, required=False,
    )

    class Meta:
        model = Character
        fields = [
            'id', 'world', 'owner_email', 'hp', 'position_x', 'position_y',
            'inventory', 'equipped_weapon_id', 'appearance_skin', 'updated_at',
        ]
        read_only_fields = ['world', 'owner_email', 'updated_at']
