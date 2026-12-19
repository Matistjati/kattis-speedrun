import { connectSocket } from './socketio.js';

// refreshOpenResult comes from submission_result.js, renderQueue from queue_render.js; queue.html has already used it to draw
// the data the page was served with.
const socket = connectSocket([['queue_data', (data) => { renderQueue(data); refreshOpenResult(); }]]);
socket.emit('get_queue_data');
