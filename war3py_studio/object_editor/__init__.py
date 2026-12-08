"""独立魔兽3物编编辑器数据存储子模块。"""

from .store import (
    CATEGORY_BY_KEY,
    COMMON_FIELDS,
    OBJECT_CATEGORIES,
    OBJECT_SUBCATEGORIES,
    ObjectEntry,
    format_lni_value,
    generate_slk_object_id,
    get_object_subtags,
    get_primary_subcat_label,
    is_valid_fourcc,
    load_base_templates,
    load_map_objects,
    save_map_objects,
    unquote_lni_value,
    validate_slk_object_id,
)

__all__ = [
    "ObjectEntry",
    "OBJECT_CATEGORIES",
    "OBJECT_SUBCATEGORIES",
    "CATEGORY_BY_KEY",
    "COMMON_FIELDS",
    "format_lni_value",
    "unquote_lni_value",
    "is_valid_fourcc",
    "validate_slk_object_id",
    "generate_slk_object_id",
    "get_object_subtags",
    "get_primary_subcat_label",
    "load_base_templates",
    "load_map_objects",
    "save_map_objects",
]
