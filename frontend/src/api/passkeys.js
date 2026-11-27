function decodeBase64Url(value) {
    const base64 = value.replace(/-/g, '+').replace(/_/g, '/');
    const padded = base64.padEnd(Math.ceil(base64.length / 4) * 4, '=');
    const binary = window.atob(padded);
    return Uint8Array.from(binary, character => character.charCodeAt(0)).buffer;
}

function encodeBase64Url(value) {
    const bytes = new Uint8Array(value);
    let binary = '';
    bytes.forEach(byte => {
        binary += String.fromCharCode(byte);
    });
    return window.btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}

function serializeCredential(credential) {
    if (!credential) {
        throw new Error('The device did not return a passkey response.');
    }

    const response = credential.response;
    const serializedResponse = {
        clientDataJSON: encodeBase64Url(response.clientDataJSON),
    };

    if (response.attestationObject) {
        serializedResponse.attestationObject = encodeBase64Url(response.attestationObject);
        if (typeof response.getTransports === 'function') {
            serializedResponse.transports = response.getTransports();
        }
    } else {
        serializedResponse.authenticatorData = encodeBase64Url(response.authenticatorData);
        serializedResponse.signature = encodeBase64Url(response.signature);
        serializedResponse.userHandle = response.userHandle
            ? encodeBase64Url(response.userHandle)
            : null;
    }

    return {
        id: credential.id,
        rawId: encodeBase64Url(credential.rawId),
        type: credential.type,
        response: serializedResponse,
        authenticatorAttachment: credential.authenticatorAttachment,
        clientExtensionResults: credential.getClientExtensionResults(),
    };
}

function requirePasskeySupport() {
    if (!window.isSecureContext || !navigator.credentials?.create || !navigator.credentials?.get) {
        throw new Error('Device passkeys require a supported browser on HTTPS or localhost.');
    }
}

export function getPasskeyErrorMessage(error) {
    if (error?.name === 'NotAllowedError') {
        return 'Device verification was cancelled or timed out. Try again and complete the prompt on your device.';
    }
    if (error?.name === 'NotSupportedError') {
        return 'This browser or device does not support platform passkeys.';
    }
    if (error?.name === 'InvalidStateError') {
        return 'This voter already has a passkey on this device.';
    }
    return error?.message || 'Device verification could not be completed.';
}

export async function createPlatformPasskey(options) {
    requirePasskeySupport();
    const publicKey = {
        ...options,
        challenge: decodeBase64Url(options.challenge),
        user: {
            ...options.user,
            id: decodeBase64Url(options.user.id),
        },
        excludeCredentials: (options.excludeCredentials || []).map(credential => ({
            ...credential,
            id: decodeBase64Url(credential.id),
        })),
    };
    const credential = await navigator.credentials.create({ publicKey });
    return serializeCredential(credential);
}

export async function authenticatePlatformPasskey(options) {
    requirePasskeySupport();
    const publicKey = {
        ...options,
        challenge: decodeBase64Url(options.challenge),
        allowCredentials: (options.allowCredentials || []).map(credential => ({
            ...credential,
            id: decodeBase64Url(credential.id),
        })),
    };
    const credential = await navigator.credentials.get({ publicKey });
    return serializeCredential(credential);
}
