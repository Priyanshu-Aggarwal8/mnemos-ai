import { Injectable } from '@angular/core';
import { Subject } from 'rxjs';
import { environment } from '../../environments/environment';

@Injectable({
  providedIn: 'root'
})
export class AgentStreamService {
  public messages$ = new Subject<any>();
  private ws: WebSocket | null = null;

  connect(taskId: string, ticket?: string): void {
    this.disconnect();

    const wsUrl = environment.apiUrl
      .replace('https://', 'wss://')
      .replace('http://', 'ws://');

    const query = ticket ? `?ticket=${encodeURIComponent(ticket)}` : '';
    const socket = new WebSocket(`${wsUrl}/agents/ws/${taskId}${query}`);
    this.ws = socket;

    socket.onopen = () => {
      this.messages$.next({ status: 'connected', task_id: taskId });
    };

    socket.onmessage = (event) => {
      try {
        this.messages$.next(JSON.parse(event.data));
      } catch (e) {
        console.error('Failed to parse WS message', e);
      }
    };

    socket.onerror = (error) => {
      console.error('Stream error:', error);
      this.messages$.next({ status: 'error', message: 'WebSocket connection failed.' });
    };

    socket.onclose = (ev) => {
      if (this.ws === socket) {
        this.ws = null;
      }
      this.messages$.next({ status: 'closed', task_id: taskId, code: ev.code });
    };
  }

  disconnect(): void {
    if (!this.ws) return;
    const socket = this.ws;
    this.ws = null;
    socket.onopen = null;
    socket.onmessage = null;
    socket.onerror = null;
    socket.onclose = null;
    if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
      socket.close();
    }
  }
}