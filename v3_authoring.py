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
