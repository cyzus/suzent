package com.suzent.mobile

import android.Manifest
import android.app.ActivityManager
import android.app.Application
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseOptions
import com.google.firebase.messaging.FirebaseMessaging
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Suzent app alerts: one forwarder subscription per desktop, an FCM token shared by all of them.
 * Firebase is set up from build options, never from google-services.json, so builds without them
 * simply have no alerts.
 */
class PushAlerts private constructor(private val context: Context) {
    private val subscriptions = PushSubscriptions(context)
    private val forwarder = PushForwarder()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    // One change at a time, so a delayed category sync can't undo a newer choice.
    private val changes = Mutex()

    val available: Boolean get() = configure()

    fun subscription(desktopId: String): PushSubscription? = runCatching { subscriptions.get(desktopId) }.getOrNull()

    fun desktopFor(subscriptionId: String): String? = runCatching { subscriptions.desktopFor(subscriptionId) }.getOrNull()

    /** Registers with the forwarder and hands the desktop its send token; undone if the desktop refuses. */
    suspend fun enable(desktopId: String, client: BackendClient) = changes.withLock {
        check(configure())
        val messaging = FirebaseMessaging.getInstance()
        messaging.isAutoInitEnabled = true
        val token = messaging.token.await()
        subscriptions.remove(desktopId)?.let { deleteQuietly(it) }
        val registration = forwarder.register(BuildConfig.APPLICATION_ID, token)
        val record = PushSubscription(registration.subscriptionId, registration.phoneSecret, registration.sendToken)
        subscriptions.put(desktopId, record)
        try { client.setPushSendToken(registration.sendToken, record.events) }
        catch (failure: Exception) {
            withContext(NonCancellable) {
                subscriptions.remove(desktopId)
                deleteQuietly(record)
                stopIfUnused()
            }
            throw failure
        }
    }

    /** Sends the desktop the saved send token with the new choice, and keeps the choice only if it accepts. */
    suspend fun setCategories(desktopId: String, client: BackendClient, replies: Boolean, inbox: Boolean) = changes.withLock {
        val current = checkNotNull(subscriptions.get(desktopId))
        val updated = current.copy(replies = replies, inbox = inbox)
        client.setPushSendToken(checkNotNull(current.sendToken), updated.events)
        subscriptions.put(desktopId, updated)
    }

    /** Repeats the saved choice so the desktop holds what the switches show; failures are only logged. */
    fun syncCategories(desktopId: String, client: BackendClient) {
        scope.launch {
            changes.withLock {
                val record = subscription(desktopId) ?: return@withLock
                val sendToken = record.sendToken ?: return@withLock
                try { client.setPushSendToken(sendToken, record.events) }
                catch (failure: Exception) { android.util.Log.w("SuzentPush", "Category sync failed: ${failure.javaClass.simpleName}") }
            }
        }
    }

    /** Best effort on both sides; the switch is off afterwards either way. */
    suspend fun disable(desktopId: String, client: BackendClient?) = changes.withLock {
        try { client?.clearPushSendToken() } catch (failure: CancellationException) { throw failure } catch (_: Exception) { }
        withContext(NonCancellable) { remove(desktopId) }
    }

    /** For a forgotten desktop: the record goes now, the forwarder is told in the background. */
    fun forget(desktopId: String) {
        val record = runCatching { subscriptions.remove(desktopId) }.getOrNull() ?: return
        scope.launch { deleteQuietly(record); stopIfUnused() }
    }

    /**
     * Tells the forwarder each subscription is still in use, with the current token when there is one.
     * Returns the desktops whose subscription the forwarder no longer has.
     */
    suspend fun refresh(token: String? = null): Set<String> {
        val saved = runCatching { subscriptions.load() }.getOrDefault(emptyMap())
        if (saved.isEmpty() || !configure()) return emptySet()
        val current = token ?: withTimeoutOrNull(10_000) {
            try { FirebaseMessaging.getInstance().token.await() } catch (failure: CancellationException) { throw failure } catch (_: Exception) { null }
        }
        val gone = mutableSetOf<String>()
        for ((desktopId, subscription) in saved) {
            try { forwarder.update(subscription.phoneSecret, current) }
            catch (failure: CancellationException) { throw failure }
            catch (failure: PushForwarder.Failure) {
                if (failure.gone) { subscriptions.remove(desktopId); gone += desktopId }
            } catch (_: Exception) { }
        }
        if (gone.isNotEmpty()) stopIfUnused()
        return gone
    }

    private suspend fun remove(desktopId: String) {
        val record = runCatching { subscriptions.remove(desktopId) }.getOrNull() ?: return
        deleteQuietly(record)
        stopIfUnused()
    }

    private suspend fun deleteQuietly(record: PushSubscription) {
        try { forwarder.delete(record.phoneSecret) } catch (failure: CancellationException) { throw failure } catch (_: Exception) { }
    }

    /** With no subscription left, FCM stops fetching tokens for this install. */
    private suspend fun stopIfUnused() {
        if (runCatching { subscriptions.load().isNotEmpty() }.getOrDefault(true) || !configure()) return
        val messaging = FirebaseMessaging.getInstance()
        messaging.isAutoInitEnabled = false
        try { messaging.deleteToken().await() } catch (failure: CancellationException) { throw failure } catch (_: Exception) { }
    }

    @Synchronized
    private fun configure(): Boolean {
        if (BuildConfig.FIREBASE_APP_ID.isEmpty() || BuildConfig.FIREBASE_API_KEY.isEmpty() ||
            BuildConfig.FIREBASE_PROJECT_ID.isEmpty() || BuildConfig.FIREBASE_SENDER_ID.isEmpty()) return false
        if (FirebaseApp.getApps(context).isNotEmpty()) return true
        return runCatching {
            FirebaseApp.initializeApp(context, FirebaseOptions.Builder()
                .setApplicationId(BuildConfig.FIREBASE_APP_ID).setApiKey(BuildConfig.FIREBASE_API_KEY)
                .setProjectId(BuildConfig.FIREBASE_PROJECT_ID).setGcmSenderId(BuildConfig.FIREBASE_SENDER_ID).build())
        }.isSuccess
    }

    companion object {
        @Volatile private var instance: PushAlerts? = null

        fun get(context: Context): PushAlerts = instance ?: synchronized(this) {
            instance ?: PushAlerts(context.applicationContext).also { instance = it }
        }
    }
}

/** Firebase must exist before FCM starts the messaging service in a cold process. */
class SuzentApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        if (PushAlerts.get(this).available) AlertNotifications.createChannels(this)
    }
}

class PushMessagingService : FirebaseMessagingService() {
    override fun onNewToken(token: String) {
        runBlocking { withTimeoutOrNull(20_000) { PushAlerts.get(this@PushMessagingService).refresh(token) } }
    }

    override fun onMessageReceived(message: RemoteMessage) {
        val kind = AlertKind.of(message.data["type"])
        if (!kind.showsInForeground && inForeground()) return
        AlertNotifications.show(this, kind, message.data["subscription_id"], message.data["notification_id"])
    }

    private fun inForeground(): Boolean {
        val state = ActivityManager.RunningAppProcessInfo()
        ActivityManager.getMyMemoryState(state)
        return state.importance == ActivityManager.RunningAppProcessInfo.IMPORTANCE_FOREGROUND
    }
}

/** What a data message's `type` shows; inbox has its own channel so it can be silenced on its own. */
enum class AlertKind(val channel: String, val body: Int, val showsInForeground: Boolean = true) {
    ATTENTION(AlertNotifications.CHANNEL_ALERTS, R.string.alert_body),
    APPROVAL(AlertNotifications.CHANNEL_ALERTS, R.string.alert_body_approval),
    QUESTION(AlertNotifications.CHANNEL_ALERTS, R.string.alert_body_question),
    // A reply alert is about what the user is already looking at in the app.
    REPLY(AlertNotifications.CHANNEL_ALERTS, R.string.alert_body_reply, showsInForeground = false),
    INBOX(AlertNotifications.CHANNEL_INBOX, R.string.alert_body_inbox);

    companion object {
        fun of(type: String?): AlertKind = when (type) {
            "approval" -> APPROVAL
            "question" -> QUESTION
            "reply" -> REPLY
            "inbox" -> INBOX
            else -> ATTENTION
        }
    }
}

object AlertNotifications {
    const val EXTRA_SUBSCRIPTION = "subscription_id"
    const val CHANNEL_ALERTS = "alerts"
    const val CHANNEL_INBOX = "inbox"
    private val NOTIFICATION_ID = Regex("^[0-9a-f]{24}$")

    /** Up front, because alerts the system shows for a frozen app need their channel to exist already. */
    fun createChannels(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        manager.createNotificationChannels(listOf(
            NotificationChannel(CHANNEL_ALERTS, context.getString(R.string.alerts_channel), NotificationManager.IMPORTANCE_HIGH)
                .apply { description = context.getString(R.string.alerts_channel_description) },
            NotificationChannel(CHANNEL_INBOX, context.getString(R.string.inbox_channel), NotificationManager.IMPORTANCE_DEFAULT)
                .apply { description = context.getString(R.string.inbox_channel_description) },
        ))
    }

    fun show(context: Context, kind: AlertKind, subscriptionId: String?, notificationId: String?) {
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        createChannels(context)
        val tag = notificationId?.takeIf { it.matches(NOTIFICATION_ID) }
        val open = Intent(context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            .apply { subscriptionId?.takeIf(PushForwarder::isSubscriptionId)?.let { putExtra(EXTRA_SUBSCRIPTION, it) } }
        val pending = PendingIntent.getActivity(context, (tag ?: subscriptionId ?: "").hashCode(), open,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val body = context.getString(kind.body)
        val notification = Notification.Builder(context, kind.channel)
            .setSmallIcon(R.drawable.ic_bell)
            .setContentTitle(context.getString(R.string.alert_title))
            .setContentText(body)
            .setStyle(Notification.BigTextStyle().bigText(body))
            .setCategory(if (kind.channel == CHANNEL_ALERTS && kind != AlertKind.REPLY) Notification.CATEGORY_REMINDER else Notification.CATEGORY_MESSAGE)
            .setContentIntent(pending)
            .setAutoCancel(true)
            .build()
        manager.notify(tag, 1, notification)
    }
}
