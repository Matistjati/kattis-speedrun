import { connectSocket } from './socketio.js';

// renderQueue comes from queue_render.js; queue.html has already used it to draw
// the data the page was served with.
const socket = connectSocket([['queue_data', renderQueue]]);
socket.emit('get_queue_data');
