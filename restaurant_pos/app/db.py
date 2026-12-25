from decimal import Decimal as D
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker
from . import config
from .models import Base, User
from .services import hash_password

engine = create_engine(config.DB_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)

MENU_LIST_VIEW_SQL = """
CREATE VIEW dbo.menulist AS
SELECT id, outlet_id, sku, name_en, name_ta, category_id, kitchen_id, price,
       dine_price, parcel_price, gst_applicable, gst_rate, cgst_rate, sgst_rate,
       tax_inclusive, container_charge, service_charge, hsn_sac, veg, available,
       uom, image_path
FROM dbo.menu_items
"""

SAVE_MENU_ITEM_PROCEDURE_SQL = """
CREATE PROCEDURE dbo.save_menu_item
    @item_id INT,
    @outlet_id INT,
    @sku VARCHAR(40),
    @name_en NVARCHAR(120),
    @name_ta NVARCHAR(160),
    @category_id INT,
    @kitchen_id INT,
    @price DECIMAL(12, 2),
    @dine_price DECIMAL(12, 2),
    @parcel_price DECIMAL(12, 2),
    @gst_applicable BIT,
    @gst_rate DECIMAL(5, 2),
    @cgst_rate DECIMAL(5, 2),
    @sgst_rate DECIMAL(5, 2),
    @tax_inclusive BIT,
    @container_charge DECIMAL(12, 2),
    @service_charge DECIMAL(12, 2),
    @hsn_sac VARCHAR(10),
    @veg BIT,
    @available BIT,
    @uom VARCHAR(10),
    @image_path VARCHAR(255)
AS
BEGIN
    SET NOCOUNT ON;

    IF NOT EXISTS (SELECT 1 FROM dbo.categories WHERE id = @category_id AND outlet_id = @outlet_id)
        THROW 50003, 'Category does not belong to this outlet.', 1;
    IF @kitchen_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM dbo.kitchens WHERE id = @kitchen_id AND outlet_id = @outlet_id
    )
        THROW 50004, 'Kitchen does not belong to this outlet.', 1;

    IF @item_id IS NULL
    BEGIN
        INSERT INTO dbo.menu_items (
            outlet_id, sku, name_en, name_ta, category_id, kitchen_id, price, dine_price, parcel_price,
            gst_applicable, gst_rate, cgst_rate, sgst_rate, tax_inclusive, container_charge,
            service_charge, hsn_sac, veg, available, uom, image_path
        )
        VALUES (
            @outlet_id, @sku, @name_en, @name_ta, @category_id, @kitchen_id, @price, @dine_price,
            @parcel_price, @gst_applicable, @gst_rate, @cgst_rate, @sgst_rate, @tax_inclusive,
            @container_charge, @service_charge, @hsn_sac, @veg, @available, @uom, @image_path
        );
        SELECT CONVERT(INT, SCOPE_IDENTITY()) AS id;
        RETURN;
    END;

    UPDATE dbo.menu_items
    SET sku = @sku,
        name_en = @name_en,
        category_id = @category_id,
        kitchen_id = @kitchen_id,
        price = @price,
        dine_price = @dine_price,
        parcel_price = @parcel_price,
        gst_applicable = @gst_applicable,
        gst_rate = @gst_rate,
        cgst_rate = @cgst_rate,
        sgst_rate = @sgst_rate,
        tax_inclusive = @tax_inclusive,
        container_charge = @container_charge,
        service_charge = @service_charge,
        veg = @veg,
        available = @available
    WHERE id = @item_id AND outlet_id = @outlet_id;

    IF @@ROWCOUNT = 0
        THROW 50002, 'Menu item not found.', 1;

    SELECT @item_id AS id;
END
"""


def ensure_sql_server_menu_objects():
    if engine.dialect.name != "mssql":
        return
    with engine.begin() as connection:
        objects = dict(connection.execute(text(
            "SELECT name, type_desc FROM sys.objects "
            "WHERE schema_id = SCHEMA_ID('dbo') AND name IN ('menulist', 'save_menu_item')"
        )).all())
        if "menulist" in objects and objects["menulist"] != "VIEW":
            raise RuntimeError("dbo.menulist already exists and is not a view.")
        if "save_menu_item" in objects and objects["save_menu_item"] != "SQL_STORED_PROCEDURE":
            raise RuntimeError("dbo.save_menu_item already exists and is not a stored procedure.")
        view_sql = MENU_LIST_VIEW_SQL.replace(
            "CREATE VIEW", "ALTER VIEW" if "menulist" in objects else "CREATE VIEW", 1,
        )
        procedure_sql = SAVE_MENU_ITEM_PROCEDURE_SQL.replace(
            "CREATE PROCEDURE",
            "ALTER PROCEDURE" if "save_menu_item" in objects else "CREATE PROCEDURE", 1,
        )
        connection.exec_driver_sql(view_sql)
        connection.exec_driver_sql(procedure_sql)


def migrate_sql_server_outlets():
    if engine.dialect.name != "mssql":
        return
    with engine.begin() as connection:
        outlet_id = connection.execute(text(
            "SELECT TOP (1) id FROM dbo.outlets ORDER BY id"
        )).scalar()
        if outlet_id is None:
            outlet_name = connection.execute(text(
                "SELECT TOP (1) value FROM dbo.settings WHERE [key] = 'restaurant_name'"
            )).scalar() or "Main Outlet"
            outlet_id = connection.execute(text(
                "INSERT INTO dbo.outlets (name, active) OUTPUT inserted.id VALUES (:name, 1)"
            ), {"name": outlet_name}).scalar_one()

        outlet_tables = ("halls", "kitchens", "printers", "categories", "menu_items",
                         "orders", "shifts", "day_closings")
        for table in outlet_tables:
            exists = connection.execute(text(
                "SELECT 1 FROM sys.tables WHERE object_id = OBJECT_ID(:name)"
            ), {"name": f"dbo.{table}"}).scalar()
            if not exists:
                continue
            column_exists = connection.execute(text(
                "SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(:name) AND name = 'outlet_id'"
            ), {"name": f"dbo.{table}"}).scalar()
            if not column_exists:
                connection.exec_driver_sql(f"ALTER TABLE dbo.{table} ADD outlet_id INT NULL")
            connection.execute(text(
                f"UPDATE dbo.{table} SET outlet_id = :outlet_id WHERE outlet_id IS NULL"
            ), {"outlet_id": outlet_id})
            connection.exec_driver_sql(f"ALTER TABLE dbo.{table} ALTER COLUMN outlet_id INT NOT NULL")
            default_name = f"DF_{table}_outlet_id"
            has_default = connection.execute(text(
                "SELECT 1 FROM sys.default_constraints WHERE parent_object_id = OBJECT_ID(:table) "
                "AND name = :constraint"
            ), {"table": f"dbo.{table}", "constraint": default_name}).scalar()
            if not has_default:
                connection.exec_driver_sql(
                    f"ALTER TABLE dbo.{table} ADD CONSTRAINT {default_name} DEFAULT (1) FOR outlet_id"
                )
            has_fk = connection.execute(text("""
                SELECT 1 FROM sys.foreign_key_columns fkc
                JOIN sys.columns c ON c.object_id = fkc.parent_object_id AND c.column_id = fkc.parent_column_id
                WHERE fkc.parent_object_id = OBJECT_ID(:table)
                  AND fkc.referenced_object_id = OBJECT_ID('dbo.outlets') AND c.name = 'outlet_id'
            """), {"table": f"dbo.{table}"}).scalar()
            if not has_fk:
                connection.exec_driver_sql(
                    f"ALTER TABLE dbo.{table} ADD CONSTRAINT FK_{table}_outlet "
                    "FOREIGN KEY (outlet_id) REFERENCES dbo.outlets(id)"
                )

        additive_columns = {
            "categories": {
                "parent_id": "INT NULL",
            },
            "menu_items": {
                "dine_price": "DECIMAL(12,2) NULL",
                "parcel_price": "DECIMAL(12,2) NULL",
                "cgst_rate": "DECIMAL(5,2) NULL",
                "sgst_rate": "DECIMAL(5,2) NULL",
                "container_charge": "DECIMAL(12,2) NULL",
                "service_charge": "DECIMAL(12,2) NULL",
            },
            "order_items": {
                "cgst_rate": "DECIMAL(5,2) NOT NULL CONSTRAINT DF_order_items_cgst_rate DEFAULT (0)",
                "sgst_rate": "DECIMAL(5,2) NOT NULL CONSTRAINT DF_order_items_sgst_rate DEFAULT (0)",
                "container_charge": "DECIMAL(12,2) NOT NULL CONSTRAINT DF_order_items_container_charge DEFAULT (0)",
                "service_charge": "DECIMAL(12,2) NOT NULL CONSTRAINT DF_order_items_service_charge DEFAULT (0)",
            },
            "invoices": {
                "container_charge": "DECIMAL(12,2) NOT NULL CONSTRAINT DF_invoices_container_charge DEFAULT (0)",
            },
        }
        for table, columns in additive_columns.items():
            for column, definition in columns.items():
                exists = connection.execute(text(
                    "SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(:name) AND name = :column"
                ), {"name": f"dbo.{table}", "column": column}).scalar()
                if not exists:
                    connection.exec_driver_sql(f"ALTER TABLE dbo.{table} ADD {column} {definition}")

        parent_fk = connection.execute(text("""
            SELECT 1 FROM sys.foreign_key_columns fkc
            JOIN sys.columns c ON c.object_id = fkc.parent_object_id AND c.column_id = fkc.parent_column_id
            WHERE fkc.parent_object_id = OBJECT_ID('dbo.categories')
              AND fkc.referenced_object_id = OBJECT_ID('dbo.categories') AND c.name = 'parent_id'
        """)).scalar()
        if not parent_fk:
            connection.exec_driver_sql(
                "ALTER TABLE dbo.categories ADD CONSTRAINT FK_categories_parent "
                "FOREIGN KEY (parent_id) REFERENCES dbo.categories(id)"
            )

        connection.exec_driver_sql("""
            UPDATE dbo.menu_items SET
                dine_price = COALESCE(dine_price, price),
                parcel_price = COALESCE(parcel_price, price),
                cgst_rate = COALESCE(cgst_rate, CASE WHEN gst_applicable = 1 THEN gst_rate / 2 ELSE 0 END),
                sgst_rate = COALESCE(sgst_rate, CASE WHEN gst_applicable = 1 THEN gst_rate / 2 ELSE 0 END),
                container_charge = COALESCE(container_charge, 0),
                service_charge = COALESCE(service_charge, 0)
        """)
        for column, sql_type, default in (
            ("dine_price", "DECIMAL(12,2)", "0"),
            ("parcel_price", "DECIMAL(12,2)", "0"),
            ("cgst_rate", "DECIMAL(5,2)", "0"),
            ("sgst_rate", "DECIMAL(5,2)", "0"),
            ("container_charge", "DECIMAL(12,2)", "0"),
            ("service_charge", "DECIMAL(12,2)", "0"),
        ):
            connection.exec_driver_sql(
                f"ALTER TABLE dbo.menu_items ALTER COLUMN {column} {sql_type} NOT NULL"
            )
            default_name = f"DF_menu_items_{column}"
            has_default = connection.execute(text(
                "SELECT 1 FROM sys.default_constraints WHERE parent_object_id = OBJECT_ID('dbo.menu_items') "
                "AND name = :name"
            ), {"name": default_name}).scalar()
            if not has_default:
                connection.exec_driver_sql(
                    f"ALTER TABLE dbo.menu_items ADD CONSTRAINT {default_name} DEFAULT ({default}) FOR {column}"
                )

        for table, target_columns, old_unique_column in (
            ("halls", ("outlet_id", "name"), "name"),
            ("kitchens", ("outlet_id", "name"), "name"),
            ("menu_items", ("outlet_id", "sku"), "sku"),
            ("day_closings", ("outlet_id", "business_date"), "business_date"),
        ):
            indexes = connection.execute(text("""
                SELECT i.name, i.is_unique_constraint, c.name, ic.key_ordinal
                FROM sys.indexes i
                JOIN sys.index_columns ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id
                JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
                WHERE i.object_id = OBJECT_ID(:table) AND i.is_unique = 1 AND ic.is_included_column = 0
                ORDER BY i.name, ic.key_ordinal
            """), {"table": f"dbo.{table}"}).all()
            grouped = {}
            for index_name, is_constraint, column_name, _ in indexes:
                entry = grouped.setdefault(index_name, {"constraint": is_constraint, "columns": []})
                entry["columns"].append(column_name)
            has_target = any(tuple(entry["columns"]) == target_columns for entry in grouped.values())
            for index_name, entry in grouped.items():
                if entry["columns"] == [old_unique_column]:
                    if entry["constraint"]:
                        connection.exec_driver_sql(
                            f"ALTER TABLE dbo.{table} DROP CONSTRAINT [{index_name}]"
                        )
                    else:
                        connection.exec_driver_sql(f"DROP INDEX [{index_name}] ON dbo.{table}")
            if not has_target:
                constraint = f"UQ_{table}_outlet"
                connection.exec_driver_sql(
                    f"ALTER TABLE dbo.{table} ADD CONSTRAINT {constraint} "
                    f"UNIQUE ({', '.join(target_columns)})"
                )

        connection.execute(text("""
            INSERT INTO dbo.outlet_settings (outlet_id, [key], value)
            SELECT :outlet_id, s.[key], s.value
            FROM dbo.settings s
            WHERE NOT EXISTS (
                SELECT 1 FROM dbo.outlet_settings os
                WHERE os.outlet_id = :outlet_id AND os.[key] = s.[key]
            )
        """), {"outlet_id": outlet_id})
        connection.execute(text("""
            MERGE dbo.outlet_settings AS target
            USING (VALUES
                (:outlet_id, 'tax_enabled', 'true'),
                (:outlet_id, 'global_gst_enabled', 'true'),
                (:outlet_id, 'global_cgst_rate', '2.5'),
                (:outlet_id, 'global_sgst_rate', '2.5'),
                (:outlet_id, 'global_service_enabled', 'false'),
                (:outlet_id, 'global_service_pct', '0')
            ) AS source(outlet_id, [key], value)
            ON target.outlet_id = source.outlet_id AND target.[key] = source.[key]
            WHEN NOT MATCHED THEN INSERT (outlet_id, [key], value)
                VALUES (source.outlet_id, source.[key], source.value);
        """), {"outlet_id": outlet_id})
def ensure_default_outlet():
    from .models import Outlet, OutletSetting, Setting

    with SessionLocal.begin() as session:
        outlet = session.scalar(select(Outlet).order_by(Outlet.id).limit(1))
        if outlet is None:
            legacy_name = session.get(Setting, "restaurant_name")
            outlet = Outlet(name=legacy_name.value.strip() if legacy_name and legacy_name.value.strip() else "Main Outlet")
            session.add(outlet)
            session.flush()
        for legacy in session.scalars(select(Setting)):
            if session.get(OutletSetting, (outlet.id, legacy.key)) is None:
                session.add(OutletSetting(outlet_id=outlet.id, key=legacy.key, value=legacy.value))
        legacy_rate = session.get(Setting, "tax_rate")
        global_rate = D(legacy_rate.value) if legacy_rate and legacy_rate.value else D("5")
        defaults = {
            "restaurant_name": config.RESTAURANT_NAME,
            "tax_enabled": "true",
            "global_gst_enabled": "true",
            "global_cgst_rate": str(global_rate / 2),
            "global_sgst_rate": str(global_rate / 2),
            "global_service_enabled": "false",
            "global_service_pct": "0",
        }
        for key, value in defaults.items():
            if session.get(OutletSetting, (outlet.id, key)) is None:
                session.add(OutletSetting(outlet_id=outlet.id, key=key, value=value))


def init_db():
    Base.metadata.create_all(engine)
    ensure_default_outlet()
    migrate_sql_server_outlets()
    ensure_sql_server_menu_objects()
    with SessionLocal.begin() as s:
        if not s.scalar(select(User).limit(1)):
            if not config.BOOTSTRAP_ADMIN_PASSWORD:
                raise RuntimeError("Set POS_ADMIN_PASSWORD in .env for first run")
            s.add(User(username="admin", full_name="Administrator", role="super_admin",
                       password_hash=hash_password(config.BOOTSTRAP_ADMIN_PASSWORD)))
