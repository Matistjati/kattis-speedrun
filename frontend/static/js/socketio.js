// One connection per page, whatever number of scripts use it.
let socket = null;

export function connectSocket(callbacks) {
    socket ??= io();

    callbacks.forEach(([eventName, callback]) => socket.on(eventName, callback));
    return socket;
}
