-- Initial database setup for AI Code Reviewer
-- This file is optional as SQLAlchemy will create tables automatically

-- Create database if it doesn't exist (handled by Docker environment variables)
-- CREATE DATABASE IF NOT EXISTS codereview;

-- Grant permissions (handled by Docker environment variables)
-- GRANT ALL PRIVILEGES ON DATABASE codereview TO postgres;

-- The application will create all necessary tables automatically via SQLAlchemy
-- when it starts up using Base.metadata.create_all()