"""Task acceptance before image-fit ranking; independent of candidate names/holdout."""
import math

POLICY = {
    'id': 'task_acceptance_then_fit_v2',
    'order': ['complete_numerically_valid_and_real_alignment_eligible',
              'sustained_lift_and_hold', 'released_settled_inside_bowl',
              'minimum_fit_loss', 'minimum_translation_norm', 'stable_candidate_id'],
    'thresholds_inherited_from_evaluator': {'minimum_lift_clearance_m': .005,
        'minimum_bilateral_force_N': .1, 'minimum_hold_duration_s': .2,
        'maximum_COM_drift_in_TCP_m': .02, 'final_rest_window_s': .5},
    'release_window_review_s': [16., 20.475],
    'impact_policy': 'Inspect release/entry/rebound/settling separately; ordinary bowl contact is necessary. No uncalibrated impact-force cutoff or new impact penalty is invented.',
    'ranking_uses_holdout': False,
    'no_success_policy': 'Return best real-aligned diagnostic candidate for continued search/display, explicitly not an accepted task result.'}


def eligible(candidate):
    loss=candidate.get('fit_loss')
    return (candidate.get('valid') is True and candidate.get('eligible') is True
            and isinstance(loss,(int,float)) and not isinstance(loss,bool) and math.isfinite(loss))


def task_reasons(candidate):
    task=candidate.get('task') or {};c=task.get('containment') or {};reasons=[]
    if not eligible(candidate):reasons.append('execution_or_real_alignment_failed')
    if task.get('lift_and_hold') is not True:reasons.append('stable_lift_and_hold_failed')
    for key in ('final_settled_in_assumed_bowl','contained_all_tail_samples','rest_all_tail_samples',
                'bowl_contact_all_tail_samples','gripper_released'):
        if c.get(key) is not True:reasons.append(key+'_failed')
    if task.get('placement_success') is not True:reasons.append('complete_task_evidence_failed')
    return reasons


def accepted(candidate):return not task_reasons(candidate)


def rank(candidate):
    return (0 if accepted(candidate) else 1, candidate['fit_loss'],
            math.sqrt(sum(x*x for x in candidate['translation_world_m'])),candidate['id'])


def best(history):
    choices=[c for c in history if eligible(c)]
    if not choices:raise ValueError('No numerically valid real-aligned evaluated candidate')
    return min(choices,key=rank)


def select(history):
    chosen=best(history)
    return {'policy':POLICY,'selected_candidate':chosen['id'],
            'status':'accepted_task_result' if accepted(chosen) else 'diagnostic_only_no_task_success',
            'candidates':[{'id':c['id'],'accepted':accepted(c),'rejection_reasons':task_reasons(c),
                           'fit_loss':c.get('fit_loss')} for c in history]}
