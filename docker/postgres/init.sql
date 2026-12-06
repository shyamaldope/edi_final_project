-- Runs once, the first time the database volume is created.
-- Creates a separate database for the test suite so tests never touch dev data.
CREATE DATABASE edi_test;
