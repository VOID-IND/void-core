import uuid
from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict, StrictBool


class DeveloperPreference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


class UserProfileUpdate(BaseModel):
    display_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    occupation: Optional[str] = Field(default=None, max_length=120)
    company_name: Optional[str] = Field(default=None, max_length=150)
    designation: Optional[str] = Field(default=None, max_length=150)
    bio: Optional[str] = Field(default=None, max_length=2000)
    location: Optional[str] = Field(default=None, max_length=150)
    website_url: Optional[str] = Field(default=None, max_length=500)
    github_url: Optional[str] = Field(default=None, max_length=500)
    linkedin_url: Optional[str] = Field(default=None, max_length=500)
    skills_tags: Optional[List[str]] = None


class UserResponse(BaseModel):
    id: uuid.UUID
    email: Optional[str] = None
    display_name: str
    avatar_url: Optional[str] = None
    is_private_member: bool
    is_email_verified: bool
    developer_enabled: bool = False
    scoped_workspace_id: Optional[uuid.UUID] = None
    auth_provider: Optional[str] = None
    occupation: Optional[str] = None
    company_name: Optional[str] = None
    designation: Optional[str] = None
    bio: Optional[str] = None
    location: Optional[str] = None
    website_url: Optional[str] = None
    github_url: Optional[str] = None
    linkedin_url: Optional[str] = None
    skills_tags: List[str] = []
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
