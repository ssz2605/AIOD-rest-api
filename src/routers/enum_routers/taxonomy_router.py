from collections import defaultdict
from typing import Type

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from database.model.named_relation import Taxonomy
from routers.enum_routers.enum_router import EnumRouter
from database.session import DbSession
from versioning import Version


class TaxonomyRead(BaseModel):
    term: str = Field(description="A short, unique name for the term.")
    definition: str = Field(description="The definition of the term.")


class TaxonomyHierarchy(TaxonomyRead):
    subterms: list["TaxonomyHierarchy"] = Field(
        description="Direct subterms of this term.", default_factory=list
    )


class TaxonomyRouter(EnumRouter):
    def __init__(self, resource_class: Type[Taxonomy]):
        super().__init__(resource_class)

    def create(self, url_prefix: str, version: Version = Version.LATEST) -> APIRouter:
        router = APIRouter()
        default_kwargs = {
            "response_model_exclude_none": True,
            "tags": ["Taxonomies"],
            "endpoint": self.get_official_terms_func(),
            "response_model": list[TaxonomyHierarchy],
            "name": self.resource_name,
        }

        new_path = f"/{self.resource_class.__plural__.replace(' ', '_')}"
        router.add_api_route(
            path=new_path,
            description=f"List definitions and descriptions of all valid {self.resource_class.__plural__}.",  # noqa: E501
            **default_kwargs,
        )
        old_path = f"/{self.resource_name_plural}"
        if version == Version.V2 and old_path != new_path:
            router.add_api_route(
                path=old_path,
                deprecated=True,
                description=(
                    "List definitions and descriptions of all valid "
                    f"{self.resource_class.__plural__}. "
                    f"Deprecated: use `{new_path}` instead."
                ),
                **default_kwargs,
            )
        return router

    def get_official_terms_func(self):
        def get_official():
            with DbSession() as session:
                # Fetch all terms at once: following `term.children` runs a query per term.
                query = select(self.resource_class).order_by(self.resource_class.identifier)
                terms = session.scalars(query).all()

                children = defaultdict(list)
                for term in terms:
                    children[term.parent_id].append(term)

                def create_hierarchical_representation(term):
                    subterms = [
                        create_hierarchical_representation(child)
                        for child in children[term.identifier]
                    ]
                    return TaxonomyHierarchy(
                        term=term.name, definition=term.definition, subterms=subterms
                    )

                # TODO: With Pydantic V2 this can be 'automatic' by using `serialization_alias`
                return [
                    create_hierarchical_representation(term)
                    for term in children[None]
                    if term.official
                ]

        return get_official
