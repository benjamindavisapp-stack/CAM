-- Vectric tool database (.vtdb) schema, tool-database migration 11.1.
-- Captured from a .vtdb written by a current Vectric release so generated files match
-- what VCarve expects. Do not edit by hand.

CREATE TABLE "migration" (
	"version"	INTEGER NOT NULL,
	"subversion"	INTEGER NOT NULL,
	"name"	TEXT NOT NULL,
	"checksum"	TEXT NOT NULL,
	PRIMARY KEY("version","subversion")
);

CREATE TABLE "version" (
	"version"	INTEGER NOT NULL UNIQUE,
	PRIMARY KEY("version")
);

CREATE TABLE "tool_tree_entry" (
	"id"	TEXT NOT NULL UNIQUE,
	"parent_group_id"	TEXT,
	"sibling_order"	INTEGER NOT NULL,
	"tool_geometry_id"	TEXT UNIQUE,
	"name"	TEXT,
	"notes"	TEXT,
	"expanded"	INTEGER,
	FOREIGN KEY("tool_geometry_id") REFERENCES "tool_geometry"("id"),
	PRIMARY KEY("id","parent_group_id","sibling_order"),
	FOREIGN KEY("parent_group_id") REFERENCES "tool_tree_entry"("id")
);

CREATE TABLE "machine" (
	"id"	TEXT NOT NULL UNIQUE,
	"name"	TEXT NOT NULL UNIQUE,
	"make"	TEXT,
	"model"	TEXT,
	"controller_type"	TEXT,
	"dimensions_units"	INTEGER,
	"max_width"	REAL,
	"max_height"	REAL,
	"support_rotary"	INTEGER,
	"support_tool_change"	INTEGER, "has_laser_head" INTEGER,
	PRIMARY KEY("id")
);

CREATE TABLE "material" (
	"id"	TEXT NOT NULL UNIQUE,
	"name"	TEXT NOT NULL UNIQUE,
	PRIMARY KEY("id")
);

CREATE TABLE "tool_cutting_data" (
	"id"	TEXT NOT NULL UNIQUE,
	"rate_units"	INTEGER NOT NULL,
	"feed_rate"	REAL,
	"plunge_rate"	REAL,
	"spindle_speed"	INTEGER,
	"spindle_dir"	INTEGER,
	"stepdown"	REAL,
	"stepover"	REAL,
	"clear_stepover"	REAL,
	"thread_depth"	REAL,
	"thread_step_in"	REAL,
	"laser_power"	REAL,
	"laser_passes"	INTEGER,
	"laser_burn_rate"	REAL,
	"line_width"	REAL, "length_units" INTEGER NOT NULL DEFAULT 0, "tool_number" INTEGER, "laser_kerf" INTEGER, "notes" TEXT,
	PRIMARY KEY("id")
);

CREATE TABLE "tool_entity" (
	"id"	TEXT NOT NULL UNIQUE,
	"material_id"	TEXT,
	"machine_id"	TEXT,
	"tool_geometry_id"	TEXT,
	"tool_cutting_data_id"	TEXT NOT NULL,
	PRIMARY KEY("tool_geometry_id","material_id","machine_id"),
	FOREIGN KEY("material_id") REFERENCES "material"("id"),
	FOREIGN KEY("machine_id") REFERENCES "machine"("id"),
	FOREIGN KEY("tool_geometry_id") REFERENCES "tool_geometry"("id"),
	FOREIGN KEY("tool_cutting_data_id") REFERENCES "tool_cutting_data"("id")
);

CREATE TABLE "tool_name_format" (
	"id"	TEXT NOT NULL,
	"tool_type"	INTEGER NOT NULL UNIQUE,
	"format"	TEXT NOT NULL,
	PRIMARY KEY("id","tool_type")
);

CREATE TABLE "upload_data" (
   "id" INTEGER NOT NULL UNIQUE,
   "date_uploaded" INTEGER NOT NULL,
   PRIMARY KEY("id")
);

CREATE TABLE "drill_bank_data" (
   "id" TEXT NOT NULL UNIQUE,
   "num_horizontal_drills" INTEGER NOT NULL,
   "num_vertical_drills" INTEGER NOT NULL,
   "drill_bank_pitch" REAL NOT NULL,
   "horizontal_centre_index" INTEGER NOT NULL,
   "vertical_centre_index" INTEGER NOT NULL,
   "origin_index" INTEGER NOT NULL,
   "supports_variable_depth" INTEGER NOT NULL,
   PRIMARY KEY("id")
);

CREATE TABLE "drill_bank_drill" (
   "id" TEXT NOT NULL UNIQUE,
   "drill_bank_data_id" TEXT NOT NULL,
   "global_index" INTEGER NOT NULL,
   "horizontal_index" INTEGER NOT NULL,
   "vertical_index" INTEGER NOT NULL,
   "user_drill_number" INTEGER NOT NULL,
   "on_horizontal" INTEGER NOT NULL,
   "on_vertical" INTEGER NOT NULL,
   "diameter" REAL NOT NULL,
   FOREIGN KEY("drill_bank_data_id") REFERENCES "drill_bank_data" ("id"),
   PRIMARY KEY("id")
);

CREATE TABLE "tool_geometry" (
   "id"	TEXT NOT NULL UNIQUE,
   "name_format"	TEXT NOT NULL,
   "notes"	TEXT,
   "tool_type"	INTEGER NOT NULL,
   "units"	INTEGER NOT NULL,
   "diameter"	REAL,
   "included_angle"	REAL,
   "flat_diameter"	REAL,
   "num_flutes"	INTEGER,
   "flute_length"	REAL,
   "thread_pitch"	REAL,
   "outline"	BLOB,
   "tip_radius" REAL,
   "laser_watt" INTEGER,
   "custom_attributes" TEXT,
   "tooth_size" REAL,
   "tooth_offset" REAL,
   "neck_length" REAL,
   "tooth_height" REAL,
   "threaded_length" REAL,
   "drill_bank_data_id" TEXT,
   FOREIGN KEY("drill_bank_data_id") REFERENCES "drill_bank_data" ("id"),
   PRIMARY KEY("id")
);

-- Migration history VCarve records for this schema version.
INSERT INTO "migration" VALUES (1, 0, '1_0_create_db', 'eb8956f072d5424bcfe5e0f870eb3ab8');
INSERT INTO "migration" VALUES (2, 0, '2_0_add_tip_radius', '464b7aa57046d2a2ef2dd5720a1e6bb9');
INSERT INTO "migration" VALUES (3, 0, '3_0_tool_number', '9dacf3050174eccbee215f0336e53cc1');
INSERT INTO "migration" VALUES (4, 0, '4_0_tool_name_format', '42c3df3b53166c1fdc90a9cbfea9e715');
INSERT INTO "migration" VALUES (5, 0, '5_0_laser_watt', '84a9f320f2c16fac892f5424b5996ae2');
INSERT INTO "migration" VALUES (6, 0, '6_0_upload_data', '60007cc6288adf2462b10a8aa89c6fe4');
INSERT INTO "migration" VALUES (7, 0, '7_0_custom_fields', '8493fbdc67e7b15ccafc51daed0da18c');
INSERT INTO "migration" VALUES (8, 0, '8_0_thread_milling_fields', '0b28c0b6db82b65d55f3a48be9ccd47e');
INSERT INTO "migration" VALUES (9, 0, '9_0_thread_milling_fields_2', 'ad107ae3ba987dd2976258e7792cde10');
INSERT INTO "migration" VALUES (10, 0, '10_0_laser_head', 'f33a83a72fd722ff5265f3f28cd3b1b9');
INSERT INTO "migration" VALUES (11, 0, '11_0_drill_banks', '1d242c31cf269ff56976fcaed51f2cf5');
INSERT INTO "migration" VALUES (11, 1, '11_1_burn_rate_fix', 'c199632815a253349d92a3ae96caa977');
INSERT INTO "version" VALUES (1);
