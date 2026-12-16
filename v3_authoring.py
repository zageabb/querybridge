"""Internal authorization boundary for dictionary editing. No HTTP or authentication."""
from __future__ import annotations

from typing import Callable

from v3_metadata import MetadataRepository, canonical_uuid, directory_layer, key


class AuthoringDenied(PermissionError):
    pass


class DictionaryAuthoring:
    """Trusted server code supplies the actor and policy, never request JSON.

    The policy must resolve current model/layer permissions and return literal
    True for the requested operation. No default allow policy. Authentication,
    model-level grants storage, session handling and CSRF remain route concerns.
    """

    def __init__(self, repository: MetadataRepository, *,
                 authorize: Callable[[str, str, str, str], bool]):
        if not callable(authorize):
            raise TypeError("Authorization policy required")
        self._repository = repository
        self._authorize = authorize

    def _check(self, actor, model_id, layer, operation):
        actor = key(actor)
        model_id, layer = canonical_uuid(model_id), directory_layer(layer)
        if self._authorize(actor, model_id, layer, operation) is not True:
            raise AuthoringDenied("Dictionary access denied")

    def search(self, *, actor, model_id, layer, query="", namespace_id=None,
               after=None, limit=50):
        self._check(actor, model_id, layer, "read")
        return self._repository.search_dictionary_objects(
            model_id, layer, query=query, namespace_id=namespace_id, after=after, limit=limit)

    def create(self, *, actor, model_id, layer, namespace_id, technical_key, kind, fields):
        self._check(actor, model_id, layer, "write")
        return self._repository.create_dictionary_object(
            model_id, namespace_id, layer, technical_key, kind, fields, actor=actor)

    def preview_edit(self, *, actor, model_id, layer, object_id, expected_revision,
                     technical_key=None, field_edits):
        self._check(actor, model_id, layer, "write")
        return self._repository.preview_dictionary_edit(
            model_id, layer, object_id, expected_revision=expected_revision,
            technical_key=technical_key, field_edits=field_edits)

    def commit_edit(self, *, actor, model_id, layer, object_id, expected_revision,
                    technical_key=None, field_edits, preview_digest):
        self._check(actor, model_id, layer, "write")
        return self._repository.commit_dictionary_edit(
            model_id, layer, object_id, expected_revision=expected_revision,
            technical_key=technical_key, field_edits=field_edits,
            preview_digest=preview_digest, actor=actor)


class WarehouseProjection(DictionaryAuthoring):
    """Trusted internal service; both upstream read and target access required."""

    def _projection_access(self, actor, model_id, *, write):
        self._check(actor, model_id, "source", "read")
        self._check(actor, model_id, "warehouse", "read")
        if write:
            self._check(actor, model_id, "warehouse", "write")

    def preview(self, *, actor, model_id, namespace_id, technical_key, kind,
                source_object_id, expected_source_revision, selections):
        self._projection_access(actor, model_id, write=True)
        return self._repository.preview_warehouse_projection(
            model_id, namespace_id, technical_key, kind, source_object_id,
            expected_source_revision, selections)

    def commit(self, *, actor, model_id, namespace_id, technical_key, kind,
               source_object_id, expected_source_revision, selections, preview_digest):
        self._projection_access(actor, model_id, write=True)
        return self._repository.commit_warehouse_projection(
            model_id, namespace_id, technical_key, kind, source_object_id,
            expected_source_revision, selections, preview_digest=preview_digest, actor=actor)

    def lineage(self, *, actor, model_id, target_object_id, after_id=None, limit=50):
        self._projection_access(actor, model_id, write=False)
        return self._repository.list_direct_lineage(
            model_id, target_object_id, after_id=after_id, limit=limit)


    def preview_derived(self, *, actor, model_id, namespace_id, technical_key, kind,
                        source_object_id, expected_source_revision, mappings):
        self._projection_access(actor, model_id, write=True)
        return self._repository.preview_derived_projection(
            model_id, namespace_id, technical_key, kind, source_object_id,
            expected_source_revision, mappings)

    def commit_derived(self, *, actor, model_id, namespace_id, technical_key, kind,
                       source_object_id, expected_source_revision, mappings, preview_digest):
        self._projection_access(actor, model_id, write=True)
        return self._repository.commit_derived_projection(
            model_id, namespace_id, technical_key, kind, source_object_id,
            expected_source_revision, mappings, preview_digest=preview_digest, actor=actor)

    def projection_lineage(self, *, actor, model_id, target_object_id, after_id=None, limit=50):
        self._projection_access(actor, model_id, write=False)
        return self._repository.list_projection_lineage(
            model_id, target_object_id, after_id=after_id, limit=limit)


    def preview_chain(self, *, actor, model_id, namespace_id, technical_key, kind,
                      upstream_object_id, expected_upstream_revision, mappings):
        # Source read remains required because ancestor validation traverses
        # source metadata as well as warehouse metadata.
        self._projection_access(actor, model_id, write=True)
        return self._repository.preview_warehouse_chain(
            model_id, namespace_id, technical_key, kind, upstream_object_id,
            expected_upstream_revision, mappings)

    def commit_chain(self, *, actor, model_id, namespace_id, technical_key, kind,
                     upstream_object_id, expected_upstream_revision, mappings, preview_digest):
        self._projection_access(actor, model_id, write=True)
        return self._repository.commit_warehouse_chain(
            model_id, namespace_id, technical_key, kind, upstream_object_id,
            expected_upstream_revision, mappings, preview_digest=preview_digest, actor=actor)


    def preview_multi(self, *, actor, model_id, namespace_id, technical_key, kind,
                      upstream_objects, mappings):
        self._projection_access(actor, model_id, write=True)
        return self._repository.preview_multi_projection(
            model_id, namespace_id, technical_key, kind, upstream_objects, mappings)

    def commit_multi(self, *, actor, model_id, namespace_id, technical_key, kind,
                     upstream_objects, mappings, preview_digest):
        self._projection_access(actor, model_id, write=True)
        return self._repository.commit_multi_projection(
            model_id, namespace_id, technical_key, kind, upstream_objects, mappings,
            preview_digest=preview_digest, actor=actor)


class RelationshipAuthoring(DictionaryAuthoring):
    """Trusted model/layer authorization; independent of field lineage."""

    def preview(self, *, actor, model_id, layer, owner_namespace_id, definition):
        self._check(actor,model_id,layer,"read")
        self._check(actor,model_id,layer,"write")
        return self._repository.preview_relationship(model_id,layer,owner_namespace_id,definition)

    def commit(self, *, actor, model_id, layer, owner_namespace_id, definition, preview_digest):
        self._check(actor,model_id,layer,"read")
        self._check(actor,model_id,layer,"write")
        return self._repository.commit_relationship(model_id,layer,owner_namespace_id,definition,
                                                    preview_digest=preview_digest,actor=actor)

    def list(self, *, actor, model_id, layer, owner_namespace_id, after_id=None, limit=50):
        self._check(actor,model_id,layer,"read")
        return self._repository.list_relationships(model_id,layer,owner_namespace_id,after_id=after_id,limit=limit)

    def detail(self, *, actor, model_id, layer, relationship_id):
        self._check(actor,model_id,layer,"read")
        return self._repository.get_relationship(model_id,layer,relationship_id)

    def inherited_candidate(self, *, actor, model_id, upstream_layer, relationship_id,
                            owner_namespace_id, left_object_id, right_object_id):
        # Traversal can pass through either layer. Both model grants must be
        # current even when the selected upstream relationship is warehouse.
        self._check(actor,model_id,"source","read")
        self._check(actor,model_id,"warehouse","read")
        return self._repository.inherited_relationship_candidate(
            model_id,upstream_layer,relationship_id,owner_namespace_id,left_object_id,right_object_id)

    def _policy_access(self, actor, model_id, *, write):
        self._check(actor,model_id,"source","read")
        self._check(actor,model_id,"warehouse","read")
        if write:
            self._check(actor,model_id,"warehouse","write")

    def preview_policy(self, *, actor, model_id, upstream_layer, relationship_id,
                       owner_namespace_id, left_object_id, right_object_id, decision,
                       replacement_relationship_id, evidence, expected_revision):
        self._policy_access(actor,model_id,write=True)
        return self._repository.preview_relationship_policy(model_id,upstream_layer,relationship_id,
            owner_namespace_id,left_object_id,right_object_id,decision=decision,
            replacement_relationship_id=replacement_relationship_id,evidence=evidence,expected_revision=expected_revision)

    def commit_policy(self, *, actor, model_id, upstream_layer, relationship_id,
                      owner_namespace_id, left_object_id, right_object_id, decision,
                      replacement_relationship_id, evidence, expected_revision, preview_digest):
        self._policy_access(actor,model_id,write=True)
        return self._repository.commit_relationship_policy(model_id,upstream_layer,relationship_id,
            owner_namespace_id,left_object_id,right_object_id,decision=decision,
            replacement_relationship_id=replacement_relationship_id,evidence=evidence,expected_revision=expected_revision,
            preview_digest=preview_digest,actor=actor)

    def resolve_policy(self, *, actor, model_id, upstream_layer, relationship_id,
                       owner_namespace_id, left_object_id, right_object_id):
        self._policy_access(actor,model_id,write=False)
        return self._repository.resolve_relationship_policy(model_id,upstream_layer,relationship_id,
            owner_namespace_id,left_object_id,right_object_id)

    def list_policies(self, *, actor, model_id, owner_namespace_id, after_id=None, limit=50):
        self._policy_access(actor,model_id,write=False)
        return self._repository.list_relationship_policies(model_id,owner_namespace_id,after_id=after_id,limit=limit)
