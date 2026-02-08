"""
Database Detector Module
========================

Detects database models and schemas across different ORMs:
- Python: SQLAlchemy, Django ORM
- JavaScript/TypeScript: Prisma, TypeORM, Drizzle, Mongoose
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from .base import SKIP_DIRS, BaseAnalyzer


class DatabaseDetector(BaseAnalyzer):
    """Detects database models across multiple ORMs."""

    def __init__(self, path: Path):
        super().__init__(path)
        self._content_cache: dict[Path, str] = {}

    def _get_file_content(self, file_path: Path) -> str:
        """Read and cache file content."""
        if file_path not in self._content_cache:
            try:
                self._content_cache[file_path] = file_path.read_text()
            except (OSError, UnicodeDecodeError):
                self._content_cache[file_path] = ""
        return self._content_cache[file_path]

    def detect_all_models(self) -> dict:
        """Detect all database models across different ORMs."""
        # Single pass file discovery
        files_by_ext: dict[str, list[Path]] = {
            ".py": [],
            ".ts": [],
            ".js": [],
            ".prisma": [],
        }

        for root, dirs, files in os.walk(self.path):
            # Skip directories in SKIP_DIRS
            dirs[:] = [
                d
                for d in dirs
                if d not in SKIP_DIRS and not d.startswith(".") and not d.endswith(".egg-info")
            ]

            for file in files:
                file_path = Path(root) / file
                ext = file_path.suffix
                if ext in files_by_ext:
                    files_by_ext[ext].append(file_path)


        models = {}

        # Python SQLAlchemy
        models.update(self._detect_sqlalchemy_models(files_by_ext[".py"]))

        # Python Django
        models.update(self._detect_django_models(files_by_ext[".py"]))

        # Prisma schema
        models.update(self._detect_prisma_models(files_by_ext[".prisma"]))

        # TypeORM entities
        models.update(self._detect_typeorm_models(files_by_ext[".ts"]))

        # Drizzle schema
        models.update(self._detect_drizzle_models(files_by_ext[".ts"]))

        # Mongoose models
        models.update(
            self._detect_mongoose_models(files_by_ext[".js"], files_by_ext[".ts"])
        )

        return models

    def _detect_sqlalchemy_models(self, py_files: list[Path]) -> dict:
        """Detect SQLAlchemy models."""
        models = {}

        for file_path in py_files:
            content = self._get_file_content(file_path)
            if not content:
                continue

            # Find class definitions that inherit from Base or db.Model
            class_pattern = (
                r"class\s+(\w+)\([^)]*(?:Base|db\.Model|DeclarativeBase)[^)]*\):"
            )
            matches = re.finditer(class_pattern, content)

            for match in matches:
                model_name = match.group(1)

                # Extract table name if defined
                table_match = re.search(r'__tablename__\s*=\s*["\'](\w+)["\']', content)
                table_name = (
                    table_match.group(1) if table_match else model_name.lower() + "s"
                )

                # Extract columns
                fields = {}
                column_pattern = r"(\w+)\s*=\s*Column\((.*?)\)"
                column_matches = re.finditer(
                    column_pattern, content[match.end() : match.end() + 2000]
                )

                for col_match in column_matches:
                    field_name = col_match.group(1)
                    field_def = col_match.group(2)

                    # Detect field properties
                    is_primary = "primary_key=True" in field_def
                    is_unique = "unique=True" in field_def
                    is_nullable = "nullable=False" not in field_def

                    # Extract type
                    type_match = re.search(
                        r"(Integer|String|Text|Boolean|DateTime|Float|JSON)", field_def
                    )
                    field_type = type_match.group(1) if type_match else "Unknown"

                    fields[field_name] = {
                        "type": field_type,
                        "primary_key": is_primary,
                        "unique": is_unique,
                        "nullable": is_nullable,
                    }

                if fields:  # Only add if we found fields
                    models[model_name] = {
                        "table": table_name,
                        "fields": fields,
                        "file": str(file_path.relative_to(self.path)),
                        "orm": "SQLAlchemy",
                    }

        return models

    def _detect_django_models(self, py_files: list[Path]) -> dict:
        """Detect Django models."""
        models = {}
        model_files = [
            f for f in py_files if f.name == "models.py" or f.parent.name == "models"
        ]

        for file_path in model_files:
            content = self._get_file_content(file_path)
            if not content:
                continue

            # Find class definitions that inherit from models.Model
            class_pattern = r"class\s+(\w+)\(models\.Model\):"
            matches = re.finditer(class_pattern, content)

            for match in matches:
                model_name = match.group(1)
                table_name = model_name.lower()

                # Extract fields
                fields = {}
                field_pattern = r"(\w+)\s*=\s*models\.(\w+Field)\((.*?)\)"
                field_matches = re.finditer(
                    field_pattern, content[match.end() : match.end() + 2000]
                )

                for field_match in field_matches:
                    field_name = field_match.group(1)
                    field_type = field_match.group(2)
                    field_args = field_match.group(3)

                    fields[field_name] = {
                        "type": field_type,
                        "unique": "unique=True" in field_args,
                        "nullable": "null=True" in field_args,
                    }

                if fields:
                    models[model_name] = {
                        "table": table_name,
                        "fields": fields,
                        "file": str(file_path.relative_to(self.path)),
                        "orm": "Django",
                    }

        return models

    def _detect_prisma_models(self, prisma_files: list[Path]) -> dict:
        """Detect Prisma models from schema.prisma."""
        models = {}
        schema_files = [f for f in prisma_files if f.name == "schema.prisma"]

        for schema_file in schema_files:
            content = self._get_file_content(schema_file)
            if not content:
                continue

            # Find model definitions
            model_pattern = r"model\s+(\w+)\s*\{([^}]+)\}"
            matches = re.finditer(model_pattern, content, re.MULTILINE)

            for match in matches:
                model_name = match.group(1)
                model_body = match.group(2)

                fields = {}
                # Parse fields: id Int @id @default(autoincrement())
                field_pattern = r"(\w+)\s+(\w+)([^/\n]*)"
                field_matches = re.finditer(field_pattern, model_body)

                for field_match in field_matches:
                    field_name = field_match.group(1)
                    field_type = field_match.group(2)
                    field_attrs = field_match.group(3)

                    fields[field_name] = {
                        "type": field_type,
                        "primary_key": "@id" in field_attrs,
                        "unique": "@unique" in field_attrs,
                        "nullable": "?" in field_type,
                    }

                if fields:
                    models[model_name] = {
                        "table": model_name.lower(),
                        "fields": fields,
                        "file": str(schema_file.relative_to(self.path)),
                        "orm": "Prisma",
                    }

        return models

    def _detect_typeorm_models(self, ts_files: list[Path]) -> dict:
        """Detect TypeORM entities."""
        models = {}
        entity_files = [
            f
            for f in ts_files
            if f.name.endswith(".entity.ts") or f.parent.name == "entities"
        ]

        for file_path in entity_files:
            content = self._get_file_content(file_path)
            if not content:
                continue

            # Find @Entity() class declarations
            entity_pattern = r"@Entity\([^)]*\)\s*(?:export\s+)?class\s+(\w+)"
            matches = re.finditer(entity_pattern, content)

            for match in matches:
                model_name = match.group(1)

                # Extract columns
                fields = {}
                column_pattern = (
                    r"@(PrimaryGeneratedColumn|Column)\(([^)]*)\)\s+(\w+):\s*(\w+)"
                )
                column_matches = re.finditer(column_pattern, content)

                for col_match in column_matches:
                    decorator = col_match.group(1)
                    options = col_match.group(2)
                    field_name = col_match.group(3)
                    field_type = col_match.group(4)

                    fields[field_name] = {
                        "type": field_type,
                        "primary_key": decorator == "PrimaryGeneratedColumn",
                        "unique": "unique: true" in options,
                    }

                if fields:
                    models[model_name] = {
                        "table": model_name.lower(),
                        "fields": fields,
                        "file": str(file_path.relative_to(self.path)),
                        "orm": "TypeORM",
                    }

        return models

    def _detect_drizzle_models(self, ts_files: list[Path]) -> dict:
        """Detect Drizzle ORM schemas."""
        models = {}
        schema_files = [f for f in ts_files if f.name == "schema.ts"]

        for file_path in schema_files:
            content = self._get_file_content(file_path)
            if not content:
                continue

            # Find table definitions: export const users = pgTable('users', {...})
            table_pattern = r'export\s+const\s+(\w+)\s*=\s*(?:pg|mysql|sqlite)Table\(["\'](\w+)["\']'
            matches = re.finditer(table_pattern, content)

            for match in matches:
                const_name = match.group(1)
                table_name = match.group(2)

                models[const_name] = {
                    "table": table_name,
                    "fields": {},  # Would need more parsing for fields
                    "file": str(file_path.relative_to(self.path)),
                    "orm": "Drizzle",
                }

        return models

    def _detect_mongoose_models(
        self, js_files: list[Path], ts_files: list[Path]
    ) -> dict:
        """Detect Mongoose models."""
        models = {}
        model_files = [f for f in js_files + ts_files if f.parent.name == "models"]

        for file_path in model_files:
            content = self._get_file_content(file_path)
            if not content:
                continue

            # Find mongoose.model() or new Schema()
            model_pattern = r'mongoose\.model\(["\'](\w+)["\']'
            matches = re.finditer(model_pattern, content)

            for match in matches:
                model_name = match.group(1)

                models[model_name] = {
                    "table": model_name.lower(),
                    "fields": {},
                    "file": str(file_path.relative_to(self.path)),
                    "orm": "Mongoose",
                }

        return models
