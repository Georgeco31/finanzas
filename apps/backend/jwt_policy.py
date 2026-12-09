"""Strict receiver policy applied before Agno 3.1.8's native JWT/RBAC middleware."""
import re
import jwt
from .agentos_client import AUDIENCE, ISSUER, SCOPES, RUN_SCOPES

REQUIRED = ['exp', 'sub', 'aud', 'iss', 'scopes', 'iat', 'nbf', 'jti']

class InvalidInternalJWT(Exception):
    pass

class ForbiddenInternalScopes(Exception):
    pass


def validate_internal_jwt(token, key):
    try:
        claims = jwt.decode(token, key, algorithms=['HS256'], audience=AUDIENCE, issuer=ISSUER,
                            leeway=0, options={'require': REQUIRED, 'strict_aud': True})
        if (not isinstance(claims['sub'], str) or not re.fullmatch('[0-9a-f]{32}', claims['sub'])
                or claims['aud'] != AUDIENCE or claims['iss'] != ISSUER
                or not isinstance(claims['jti'], str) or not re.fullmatch('[0-9a-f]{32}', claims['jti'])
                or any(type(claims[k]) is not int for k in ['exp', 'iat', 'nbf'])
                or not 0 < claims['exp'] - claims['iat'] <= 60 or claims['nbf'] != claims['iat']
                or not isinstance(claims['scopes'], list) or not claims['scopes']
                or any(not isinstance(s, str) or not s for s in claims['scopes'])):
            raise InvalidInternalJWT()
        if len(set(claims['scopes'])) != len(claims['scopes']) or not set(claims['scopes']).issubset(set(SCOPES+RUN_SCOPES)):
            raise ForbiddenInternalScopes()
        return claims
    except (jwt.InvalidTokenError, TypeError, ValueError, KeyError):
        raise InvalidInternalJWT() from None
